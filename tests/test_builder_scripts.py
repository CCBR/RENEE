import gzip
import json
import runpy
import sys
from pathlib import Path
from types import ModuleType

import pytest

BUILDER = Path(__file__).resolve().parents[1] / "workflow" / "scripts" / "builder"
QUALIMAP_HEADER = '"biotypes"\t"length"\t"gc"\n'


@pytest.fixture
def run_builder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(name, *args, init_globals=None):
        script = str(BUILDER / f"{name}.py")
        monkeypatch.setattr(sys, "argv", [script, *map(str, args)])
        return runpy.run_path(script, init_globals=init_globals, run_name="__main__")

    return run


@pytest.fixture
def annotation(tmp_path):
    gtf = tmp_path / "synthetic.gtf"
    gtf.write_text(
        "##gtf-version 2.2\n"
        'chrA\tfixture\tgene\t2\t7\t.\t-\t.\tgene_id "g1"; gene_name "Alpha"; gene_type "rRNA";\n'
        'chrA\tfixture\ttranscript\t2\t7\t.\t-\t.\tgene_id "g1"; transcript_id "t1";\n'
        'chrB\tfixture\tgene\t3\t9\t.\t+\t.\tgene_id "g2"; gene_biotype "coding";\n'
    )
    return gtf


def test_rrna_intervals(run_builder, annotation, tmp_path, monkeypatch, capsys):
    fasta = tmp_path / "synthetic.fa"
    fasta.write_text(">chrA\nACGTACGTACGT\n>chrB\nTGCATGCATGCA\n")
    fasta.with_suffix(".fa.fai").write_text(
        "chrA\t12\t6\t12\t13\nchrB\t12\t25\t12\t13\n"
    )
    # A prebuilt index needs no pysam. Any attempt to index would fail this test.
    monkeypatch.setitem(sys.modules, "pysam", ModuleType("pysam"))

    run_builder("create_rRNA_intervals", fasta, annotation, "synthetic")

    assert capsys.readouterr().out == (
        "@SQ\tSN:chrA\tLN:12\tAS:synthetic\n"
        "@SQ\tSN:chrB\tLN:12\tAS:synthetic\n"
        "chrA\t2\t7\t-\tg1\n"
    )


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("get_gene_annotate", '"g1"  "Alpha"  "rRNA"\n"g2"  "g2"  "coding"\n'),
        ("get_isoform_annotate", '"t1"  "t1"  "g1"  "g1"\n'),
    ],
)
def test_annotation_tables(run_builder, annotation, capsys, script, expected):
    run_builder(script, annotation)

    assert capsys.readouterr().out == expected


@pytest.fixture
def karyoplot_annotation(annotation):
    with annotation.open("a") as gtf:
        gtf.write(
            'chrB\tfixture\tgene\t10\t12\t.\t+\t.\tgene_id "g3"; gene_name "Alpha";\n'
        )
    return annotation


def test_karyoplot_beds(run_builder, karyoplot_annotation, tmp_path):
    run_builder("get_karyoplot_beds", karyoplot_annotation)

    assert {bed.name: bed.read_text() for bed in tmp_path.glob("karyobed*.bed")} == {
        "karyobed.bed": "chrA\t2\t7\t-\tAlpha\nchrB\t3\t9\t+\tg2\n",
        "karyobed.chrA.bed": "chrA\t2\t7\t-\tAlpha\n",
        "karyobed.chrB.bed": "chrB\t3\t9\t+\tg2\n",
    }


def test_karyoplot_gene_coordinates(run_builder, karyoplot_annotation, capsys):
    run_builder("get_karyoplot_gene_coordinates", karyoplot_annotation)

    assert capsys.readouterr().out == (
        "chr\tcoord\tgene_name\tstrand\nchrA\t4\tAlpha\t-\nchrB\t6\tg2\t+\n"
    )


def test_jsonmaker_writes_reference_config(run_builder, tmp_path):
    index = "/data/CCBR_Pipeliner/db/PipeDB/Indices"
    workdir = f"{index}/mm10_M21"
    output = tmp_path / "reference.json"

    def redirect_output(filename, mode):
        assert filename == f"{workdir}/mm10_M21.json"
        assert mode == "w"
        return output.open(mode)

    run_builder("jsonmaker", init_globals={"open": redirect_output})

    references = json.loads(output.read_text())["references"]
    rnaseq = references.pop("rnaseq")
    assert references == {
        "exomeseq": {},
        "genomeseq": {},
        "rnaseqvargerm": {},
        "ChIPseq": {},
    }
    assert (
        rnaseq["GENOMEFILE"]
        == rnaseq["GENOME"]
        == f"{index}/mm10_basic/indexes/mm10.fa"
    )
    assert rnaseq["GTFFILE"] == f"{index}/GTFs/mm10/gencode.vM21.annotation.gtf"
    assert rnaseq["REFFLAT"] == f"{workdir}/refFlat.txt"


def test_make_geneinfo_joins_gtf_and_annotations(
    run_builder, annotation, tmp_path, capsys
):
    (tmp_path / "annotate.genes.txt").write_text(
        '"g2"  "Beta"  "coding"\n"g1"  "Alpha"  "rRNA"\n'
    )

    run_builder("make_geneinfo", annotation)

    assert capsys.readouterr().out == (
        "chrA\t2\t7\t-\tg1\trRNA\tAlpha\nchrB\t3\t9\t+\tg2\tcoding\tBeta\n"
    )


def test_make_geneinfo_exits_on_missing_annotation_column(
    run_builder, annotation, tmp_path, capsys
):
    (tmp_path / "annotate.genes.txt").write_text('"g1"  "Alpha"\n')

    with pytest.raises(SystemExit) as exc:
        run_builder("make_geneinfo", annotation)

    assert exc.value.code is None
    assert capsys.readouterr().out == "g1\n"


def test_make_refflat_calculates_absolute_exon_bounds(run_builder, tmp_path, capsys):
    (tmp_path / "annotate.isoforms.txt").write_text('"t1"  "Isoform"  "g1"  "Alpha"\n')
    (tmp_path / "genes.ref.bed").write_text(
        "chrA\t10\t30\tt1\t0\t-\t12\t28\t0\t2\t4,6,\t0,14,\n"
    )

    run_builder("make_refFlat")

    assert (
        capsys.readouterr().out
        == "Isoform\tt1\tchrA\t-\t10\t30\t12\t28\t2\t10,24,\t14,30,\n"
    )


def test_repair_gtf_preserves_header_and_fills_exon_biotype(run_builder, tmp_path):
    gtf = tmp_path / "synthetic.gtf.gz"
    out = tmp_path / "repaired.gtf"
    with gzip.open(gtf, "wt") as handle:
        handle.write(
            "##gtf-version 2.2\n# Synthetic annotation\n"
            'chrA\tfixture\tgene\t2\t7\t.\t-\t.\tgene_id "g1"; gene_type "rRNA";\n'
            'chrA\tfixture\texon\t2\t4\t.\t-\t.\tgene_id "g1"; transcript_id "t1";\n'
        )

    run_builder("repair_gtf", gtf, out)

    version, comment, gene, exon = out.read_text().splitlines()
    assert (version, comment) == ("##gtf-version 2.2", "# Synthetic annotation")
    assert gene.split("\t")[2:5] == ["gene", "2", "7"]
    fields = exon.split("\t")
    assert fields[2:5] == ["exon", "2", "4"]
    assert 'transcript_id "t1"' in fields[8]
    assert 'gene_type "rRNA"' in fields[8]


@pytest.fixture
def qualimap_files(tmp_path):
    fasta = tmp_path / "synthetic.fa"
    fasta.write_text(">chrA\nGCAATC\n")
    return fasta, tmp_path / "synthetic.gtf", tmp_path / "qualimap.txt"


def test_qualimap_summarizes_transcripts(run_builder, qualimap_files, capsys):
    fasta, gtf, out = qualimap_files
    gtf.write_text(
        'chrA\tfixture\tgene\t1\t4\t.\t-\t.\tgene_id "g1";\n'
        'chrA\tfixture\texon\t1\t2\t.\t-\t.\tgene_id "g1"; transcript_id "t1"; gene_type "coding";\n'
        'chrA\tfixture\texon\t3\t4\t.\t-\t.\tgene_id "g1"; transcript_id "t1"; gene_type "coding";\n'
        'chrA\tfixture\texon\t1\t1\t.\t+\t.\tgene_id "g1"; transcript_id "t2"; gene_type "coding";\n'
        'missing\tfixture\texon\t1\t2\t.\t+\t.\tgene_id "g2"; transcript_id "t3"; gene_biotype "other";\n'
    )

    run_builder("generate_qualimap_ref", "-g", gtf, "-f", fasta, "-o", out)

    assert out.read_text() == (
        QUALIMAP_HEADER + '"g1"\t"coding"\t2\t75.00\n"g2"\t"other"\t0\t0.00\n'
    )
    assert (
        f"Can not locate sequence missing in {fasta}, skipping region..."
        in capsys.readouterr().out.splitlines()
    )


def test_qualimap_reports_missing_biotype(run_builder, qualimap_files):
    fasta, gtf, out = qualimap_files
    gtf.write_text(
        'chrA\tfixture\texon\t1\t2\t.\t+\t.\tgene_id "g1"; transcript_id "t1";\n'
    )

    with pytest.raises(ValueError, match=r"No biotype found for exon t1\."):
        run_builder("generate_qualimap_ref", "-g", gtf, "-f", fasta, "-o", out)

    assert out.read_text() == QUALIMAP_HEADER
