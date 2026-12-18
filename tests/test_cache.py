import argparse
import json
import os.path
import tempfile

import pytest
from ccbr_tools.pipeline.cache import get_sif_cache_dir, get_singularity_cachedir
from ccbr_tools.shell import shell_run
from renee.src.renee import __main__ as cli

renee_run = (
    "./bin/renee run "
    "--mode local --runmode init --dry-run "
    "--input .tests/*.fastq.gz "
    "--genome config/genomes/biowulf/hg38_30.json "
)


def run_in_temp(command_str):
    with tempfile.TemporaryDirectory() as tmp_dir:
        outdir = os.path.join(tmp_dir, "testout")
        output = shell_run(f"{command_str} --output {outdir}")
        if os.path.exists(os.path.join(outdir, "config.json")):
            with open(os.path.join(outdir, "config.json"), "r") as infile:
                config = json.load(infile)
        else:
            config = None
    return output, config


def test_cache_sif():
    output, config = run_in_temp(f"{renee_run} --sif-cache tests/data/sifs/")
    assertions = [
        config["images"]["arriba"].endswith(
            "tests/data/sifs/ccbr_arriba_2.0.0_v0.0.1.sif"
        ),
        "does not exist in singularity cache" in output,
    ]
    assert all(assertions)


def test_cache_nosif():
    _output, config = run_in_temp(f"{renee_run} --sif-cache not/a/path")
    assertions = [
        config["images"]["arriba"] == "docker://nciccbr/ccbr_arriba_2.0.0:v0.0.1"
    ]
    assert all(assertions)


def test_get_sif_cache_dir():
    biowulf_cache_dir = get_sif_cache_dir("biowulf")
    frce_cache_dir = get_sif_cache_dir("frce")

    assert "CCBR_Pipeliner/SIFs" in biowulf_cache_dir
    assert "CCBR-Pipelines/SIFs" in frce_cache_dir


def test_get_singularity_cachedir():
    default_cache_dir = get_singularity_cachedir("outdir")
    custom_cache_dir = get_singularity_cachedir("outdir", "cache")

    assert default_cache_dir == "outdir/.singularity"
    assert custom_cache_dir == "cache"


def test_cache_in_temp():
    with tempfile.TemporaryDirectory() as tmp_dir:
        outdir = os.path.join(tmp_dir, "testout")
        output = shell_run(f"./bin/renee cache --sif-cache {outdir} --dry-run")
    assert "Image will be pulled from" in output


def test_cache_inspects_image_uris(tmp_path, monkeypatch, capsys):
    templates = tmp_path / "config" / "containers"
    templates.mkdir(parents=True)
    (templates / "images.json").write_text(
        json.dumps({"images": {"hit": "docker://tool:1", "miss": "docker://other:2"}})
    )
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "tool_1.sif").touch()
    monkeypatch.setattr(cli, "RENEE_PATH", str(tmp_path))

    cli.cache(argparse.Namespace(sif_cache=cache, dry_run=True))

    assert capsys.readouterr().err == 'Image will be pulled from "docker://other:2".\n'


def test_singularity_cache_rejects_another_owners_cache(tmp_path, monkeypatch, capsys):
    (tmp_path / "cache").mkdir()
    monkeypatch.setattr(cli.os, "getuid", lambda: tmp_path.stat().st_uid + 1)

    with pytest.raises(SystemExit) as exc:
        cli.check_cache(argparse.ArgumentParser(), tmp_path)

    assert exc.value.code == 2
    assert "with a different owner" in capsys.readouterr().err
