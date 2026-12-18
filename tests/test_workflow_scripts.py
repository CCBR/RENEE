import runpy
import sys
from zipfile import ZipFile

import pandas as pd
import pytest
from renee.src.renee.util import renee_base
from renee.workflow.scripts import get_read_length, merge_rsem_results, pyparser


def run_script(monkeypatch, name, *args):
    path = renee_base(f"workflow/scripts/{name}.py")
    monkeypatch.setattr(sys, "argv", [path, *map(str, args)])
    runpy.run_path(path, run_name="__main__")


def test_fastqc_range_yields_maximum_read_length(tmp_path):
    fastqc = tmp_path / "sample_fastqc.zip"
    with ZipFile(fastqc, "w") as archive:
        archive.writestr(
            "sample_fastqc/fastqc_data.txt",
            "Total Sequences\t2\n  Sequence length\t50-101  \n",
        )

    assert get_read_length.get_max_read_length(fastqc) == 101


def test_selects_smallest_sufficient_star_index(tmp_path, monkeypatch, capsys):
    readlength = tmp_path / "readlength.txt"
    readlength.write_text("101\n")
    for length in (150, 100, 75):
        (tmp_path / f"genes-{length}").mkdir()
    (tmp_path / "genes-90").touch()

    run_script(monkeypatch, "optimal_read_length", readlength, tmp_path / "genes-")

    assert capsys.readouterr().out == "100\n"


def test_merge_rsem_orders_samples_and_ignores_unrelated_files(tmp_path):
    for sample, count in (("zeta", 2), ("alpha", 1)):
        (tmp_path / f"{sample}.RSEM.genes.results").write_text(
            f"gene_id\texpected_count\tTPM\tFPKM\nid\t{count}\t3\t4\n"
        )
    (tmp_path / "unrelated.txt").write_text("not a quantification")
    annotations = pd.DataFrame({"gene_id": ["id"], "GeneName": ["example"]})

    merge_rsem_results.Counts(
        "RSEM.genes.results", tmp_path, annotations, "genes", ["gene_id"]
    )

    assert (tmp_path / "RSEM.genes.expected_count.all_samples.txt").read_text() == (
        "gene_id\tGeneName\talpha\tzeta\nid\texample\t1\t2\n"
    )


def test_merge_rsem_reports_missing_arguments(monkeypatch):
    with pytest.raises(SystemExit, match=r"USAGE: python .*merge_rsem_results\.py"):
        run_script(monkeypatch, "merge_rsem_results")


def test_pyparser_distinguishes_readable_and_missing_file(tmp_path, capsys):
    path = tmp_path / "report.txt"
    path.touch()
    assert pyparser.exists(path)
    assert not pyparser.exists(tmp_path / "missing.txt")
    assert "Cannot open" in capsys.readouterr().out
