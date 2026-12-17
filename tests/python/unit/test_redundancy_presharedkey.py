import re
import shutil
import subprocess

import pytest

KEY_VAR = "redundancy_authentication_presharedkey_key"
SECRET_PATH = "/mnt/disks/secrets/admin/username_admin_password"

LEGACY_PIPELINE = (
    "cat {path} | awk '{{x=$0;for(i=length;i<51;i++)x=x \"0\";}}END{{print x}}' | base64"
)


def _password(length):
    return ("Ab1-" * 40)[:length]


def _gnu_base64_available():
    if shutil.which("bash") is None or shutil.which("base64") is None:
        return False
    out = subprocess.run(
        ["base64", "--version"], capture_output=True, text=True
    ).stdout
    return "GNU coreutils" in out


requires_gnu_base64 = pytest.mark.skipif(
    not _gnu_base64_available(),
    reason="needs GNU base64 (wraps at 76 chars) to reproduce broker behaviour",
)


def _init_script(resources):
    configmap = next(r for r in resources if r["kind"] == "ConfigMap")
    return configmap["data"]["init.sh"]


def _key_pipeline(init_script):
    match = re.search(r"export " + KEY_VAR + r"=`([^`]*)`", init_script)
    assert match, f"{KEY_VAR} export not found in init.sh"
    return match.group(1)


def _run(pipeline, password, tmp_path):
    secret = tmp_path / "username_admin_password"
    secret.write_text(password)
    cmd = pipeline.replace(SECRET_PATH, str(secret))
    result = subprocess.run(
        ["bash", "-c", f'v=`{cmd}`; printf "%s" "$v"'],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


@pytest.fixture
def ha_pipeline(render_helm_template):
    resources = render_helm_template(
        {"solace": {"redundancy": True, "usernameAdminPassword": "unused"}}
    )
    return _key_pipeline(_init_script(resources))


@requires_gnu_base64
@pytest.mark.parametrize("length", [1, 8, 50, 51, 56, 57, 64, 100, 128])
def test_presharedkey_is_single_line(ha_pipeline, tmp_path, length):
    key = _run(ha_pipeline, _password(length), tmp_path)
    assert "\n" not in key, f"key wraps for a {length}-char admin password"
    assert len(key) >= 72


@requires_gnu_base64
@pytest.mark.parametrize("length", [1, 8, 50, 51, 56])
def test_presharedkey_unchanged_for_previously_working_passwords(
    ha_pipeline, tmp_path, length
):
    password = _password(length)
    legacy = _run(LEGACY_PIPELINE.format(path=SECRET_PATH), password, tmp_path)
    assert _run(ha_pipeline, password, tmp_path) == legacy


@requires_gnu_base64
def test_presharedkey_ignores_trailing_newline_in_secret(ha_pipeline, tmp_path):
    password = _password(64)
    assert _run(ha_pipeline, password + "\n", tmp_path) == _run(
        ha_pipeline, password, tmp_path
    )


def test_presharedkey_not_set_without_redundancy(render_helm_template):
    resources = render_helm_template(
        {"solace": {"redundancy": False, "usernameAdminPassword": "unused"}}
    )
    assert KEY_VAR not in _init_script(resources)
