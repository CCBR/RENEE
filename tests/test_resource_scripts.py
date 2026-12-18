from collections.abc import Callable
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

RESOURCES = Path(__file__).resolve().parents[1] / "resources"


def _load_resource(filename: str) -> ModuleType:
    """Load a resource without running its CLI, even if it has no suffix."""
    path = RESOURCES / filename
    loader = SourceFileLoader(path.stem, str(path))
    spec = spec_from_file_location(loader.name, path, loader=loader)
    assert spec is not None
    module = module_from_spec(spec)
    loader.exec_module(module)
    return module


clean_gtf = _load_resource("clean_gtf.py")
gff3togtf = _load_resource("gff3togtf.py")
jobby = _load_resource("jobby")


def test_replace_nested_quotes() -> None:
    """Merge separately quoted text without losing attribute boundaries."""
    attrs = 'gene_id "g1"; note "first" "second"; gene_name "Example";'
    assert clean_gtf.replace_nested_quotes(attrs) == (
        'gene_id "g1"; note "first second"; gene_name "Example";'
    )


def test_escape_semicolons_inside_quotes() -> None:
    """Escape semicolons in values but not the attribute separators."""
    attrs = 'note "first;second"; gene_id "g1";'
    assert clean_gtf.url_escape_inside_quotes(attrs) == (
        'note "first%3Bsecond"; gene_id "g1";'
    )


def test_read_gff3(tmp_path: Path) -> None:
    record = "chr1\tsynthetic\tgene\t1\t10\t.\t+\t.\tID=gene-g1"
    path = tmp_path / "input.gff3"
    path.write_text(f"##gff-version 3\n\n{record}\nchr1\tincomplete\n")

    assert gff3togtf.readGff3(path) == (
        ["##gff-version 3"],
        [record.split("\t")],
    )


def test_write_gtf(tmp_path: Path) -> None:
    path = tmp_path / "output.gtf"
    record = 'chr1\tsynthetic\tgene\t1\t10\t.\t+\t.\tgene_id "g1";'

    gff3togtf.writeGTF(["# synthetic annotation", record], path)

    assert path.read_text() == f"# synthetic annotation\n{record}"


@pytest.mark.parametrize("operation", ["readlines", "write"])
def test_gff3togtf_closes_stream_after_io_error(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """Propagate an I/O failure and close the opened stream."""
    stream = StringIO()
    monkeypatch.setattr(stream, operation, Mock(side_effect=OSError("I/O failed")))
    monkeypatch.setattr(gff3togtf, "open", Mock(return_value=stream), raising=False)

    with pytest.raises(OSError, match="I/O failed"):
        if operation == "readlines":
            gff3togtf.readGff3("input.gff3")
        else:
            gff3togtf.writeGTF(["# synthetic annotation"], "output.gtf")

    assert stream.closed


def test_add_missing_preserves_original_indices() -> None:
    """Insert values relative to the original list, regardless of key order."""
    assert jobby.add_missing(["a", "b", "c"], {1: "-", 2: ["x", "y"]}) == [
        "a",
        "-",
        "b",
        "x",
        "y",
        "c",
    ]


def test_to_bytes_rounds_fractional_bytes_up() -> None:
    """A positive fractional byte rounds up instead of truncating to zero."""
    assert jobby.to_bytes("0.0001 KiB") == 1


JOB_HEADER = (
    "jobid\tjobname\tstate\tpartition\tgres\tcpus\tmem\tcpu_max\tmem_max\t"
    "timelimit\tqueued_time\tstart_time\tend_time\telapsed_time\tnodelist\t"
    "user\tstd_out\tstd_err\twork_dir"
)


@pytest.fixture
def scheduler_run(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Intercept all scheduler subprocess calls from jobby."""
    run = Mock()
    monkeypatch.setattr(jobby, "subprocess", SimpleNamespace(run=run))
    return run


def test_dashboard_cli_prints_tabular_results(
    scheduler_run: Mock, capsys: pytest.CaptureFixture[str]
) -> None:
    """Request both jobs and print the dashboard's tab-separated result."""
    rows = (
        "101\talign\tCOMPLETED\tshort\t-\t2\t2GiB\t1\t1GiB\t10:00\t00:01\t"
        "12:00\t12:01\t01:00\tn1\tuser\tout.log\terr.log\t/work\n"
        "102\tcount\tPENDING\tshort\t-\t1\t1GiB\t-\t-\t10:00\t00:02\t"
        "-\t-\t-\t-\tuser\tout.log\terr.log\t/work\n"
    )
    scheduler_run.return_value = CompletedProcess([], 0, stdout=rows, stderr="")

    jobby.dashboard_cli(["101", "102"])

    scheduler_run.assert_called_once_with(
        "dashboard_cli jobs --archive --tab --joblist 101,102 --fields "
        "jobid,jobname,state,partition,gres,cpus,mem,cpu_max,mem_max,timelimit,"
        "queued_time,start_time,end_time,elapsed_time,nodelist,user,std_out,"
        "std_err,work_dir",
        capture_output=True,
        text=True,
        shell=True,
    )
    captured = capsys.readouterr()
    assert captured.out == f"{JOB_HEADER}\n{rows}"
    assert captured.err == ""


def test_sacct_reports_memory_from_batch_step(
    scheduler_run: Mock, capsys: pytest.CaptureFixture[str]
) -> None:
    """Report batch RSS on the parent job and fill absent output paths."""
    stdout = (
        "JobID\tJobName\tState\tPartition\tReqTRES\tAllocCPUS\tReqMem\tMaxRSS\t"
        "Timelimit\tReserved\tStart\tEnd\tElapsed\tNodeList\tUser\tWorkDir\n"
        "101\talign\tCOMPLETED\tshort\tcpu=2\t2\t2G\t\t10:00\t00:01\t"
        "12:00\t12:01\t01:00\tn1\tuser\t/work\n"
        "101.batch\tbatch\tCOMPLETED\tshort\tcpu=2\t2\t2G\t1536K\t10:00\t00:01\t"
        "12:00\t12:01\t01:00\tn1\tuser\t/work\n"
        "102\tcount\tRUNNING\tshort\tcpu=1\t1\t1G\t\t10:00\t00:02\t"
        "12:01\tUnknown\t00:10\tn2\tuser\t/work\n"
    )
    scheduler_run.return_value = CompletedProcess([], 0, stdout=stdout, stderr="")

    jobby.sacct(["101", "102"])

    scheduler_run.assert_called_once_with(
        "sacct -j 101,102 -P --delimiter $'\\t' --format="
        "jobid,jobname,state,partition,reqtres,alloccpus,reqmem,maxrss,timelimit,"
        "reserved,start,end,elapsed,nodelist,user,workdir",
        capture_output=True,
        text=True,
        shell=True,
    )
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        JOB_HEADER,
        (
            "101\talign\tCOMPLETED\tshort\tcpu=2\t2\t2G\t-\t1.5MiB\t10:00\t00:01\t"
            "12:00\t12:01\t01:00\tn1\tuser\t-\t-\t/work"
        ),
        (
            "102\tcount\tRUNNING\tshort\tcpu=1\t1\t1G\t-\t-\t10:00\t00:02\t"
            "12:01\tUnknown\t00:10\tn2\tuser\t-\t-\t/work"
        ),
    ]
    assert captured.err == ""


@pytest.mark.parametrize("query", [jobby.dashboard_cli, jobby.sacct])
def test_scheduler_reports_captured_error(
    scheduler_run: Mock,
    capsys: pytest.CaptureFixture[str],
    query: Callable[[list[str]], None],
) -> None:
    """Report stderr and fail when a scheduler query returns nonzero."""
    scheduler_run.return_value = CompletedProcess(
        [], 2, stdout="partial results", stderr="scheduler unavailable"
    )

    with pytest.raises(SystemExit) as exc_info:
        query(["101"])

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == f"{JOB_HEADER}\n"
    assert "scheduler unavailable" in captured.err
