import errno
from types import SimpleNamespace

import pytest
from renee.src.renee import dryrun, orchestrate


def test_dryrun_preserves_unexpected_os_error(tmp_path, monkeypatch):
    failure = OSError(errno.EACCES, "cannot execute Snakemake")

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(dryrun.subprocess, "check_output", fail)

    with pytest.raises(OSError) as exc:
        dryrun.dryrun(tmp_path)

    assert exc.value is failure


@pytest.mark.parametrize(
    ("mode", "command", "log_name"),
    [
        ("local", "snakemake", "snakemake.log"),
        ("slurm", "resources/runner", "master.log"),
    ],
)
def test_orchestrate_creates_executor_log(
    tmp_path, monkeypatch, mode, command, log_name
):
    job = SimpleNamespace()
    submitted = []

    def submit(argv, **kwargs):
        submitted.append(argv[0])
        if mode == "slurm":
            kwargs["stdout"].write("job submitted\n")
        return job

    monkeypatch.setattr(orchestrate.subprocess, "Popen", submit)

    result = orchestrate.orchestrate(
        mode, str(tmp_path), "", None, tmp_dir=str(tmp_path), hpcname="test"
    )

    assert result is job
    assert submitted == [str(tmp_path / command) if mode == "slurm" else command]
    assert (tmp_path / "logfiles" / log_name).read_text() == (
        "job submitted\n" if mode == "slurm" else ""
    )
