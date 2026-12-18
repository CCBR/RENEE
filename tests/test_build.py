from types import SimpleNamespace

import pytest
import yaml
from renee.src.renee import __main__ as cli

renee_build = (
    "./bin/renee build "
    "--dry-run "
    "--ref-name test "
    "--ref-fa .tests/KO_S3.R1.fastq.gz "
    "--ref-gtf .tests/KO_S3.R1.fastq.gz "
    "--gtf-ver 0 "
)


@pytest.mark.parametrize("already_bound", [False, True])
def test_build_binds_shared_resources_once(tmp_path, monkeypatch, already_bound):
    shared = str(tmp_path / "references")
    other = str(tmp_path / "other")
    initial_paths = [other, shared] if already_bound else [other]
    monkeypatch.setattr(cli, "configure_build", lambda **kwargs: initial_paths)
    monkeypatch.setattr(cli, "get_hpcname", lambda: "test")
    logdir = tmp_path / "logfiles"
    logdir.mkdir()
    (logdir / "bjobid.log").write_text("123\n")
    submitted = []

    def submit(**kwargs):
        submitted.append(kwargs["additional_bind_paths"])
        return SimpleNamespace(wait=lambda: None, returncode=0)

    monkeypatch.setattr(cli, "orchestrate", submit)
    cli.build(
        SimpleNamespace(
            output=str(tmp_path),
            shared_resources=shared,
            wait=False,
            dry_run=False,
            singularity_cache=None,
            tmp_dir=str(tmp_path),
            partition=None,
            time=None,
        )
    )

    assert submitted == [f"{other},{shared}"]


def test_build_config_includes_resolved_images(tmp_path, monkeypatch):
    images = {"images": {"cached": "/tmp/cached.sif", "remote": "docker://tool:1"}}
    monkeypatch.setattr(cli, "image_cache", lambda *_: images)
    config = tmp_path / "build.yml"
    cli._configure(
        SimpleNamespace(
            ref_name="test",
            ref_fa="input.fa",
            ref_gtf="input.gtf",
            gtf_ver="1",
            output=str(tmp_path),
            small_genome=False,
            tmp_dir=str(tmp_path),
            shared_resources="",
        ),
        config,
        str(tmp_path),
    )

    assert yaml.safe_load(config.read_text())["images"] == images["images"]
