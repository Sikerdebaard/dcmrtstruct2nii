def test_package_imports():
    from dcmrtstruct2nii import dcmrtstruct2nii
    assert callable(dcmrtstruct2nii)


def test_cli_entrypoint_importable():
    from dcmrtstruct2nii.cli import dcmrtstruct2nii as cli
    assert hasattr(cli, "run")
