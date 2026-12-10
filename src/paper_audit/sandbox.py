import os
import selectors
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from .contracts import CheckResult
from .storage import file_digest, inside

DOCKER_VARS = {
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_TLS",
    "DOCKER_TLS_VERIFY",
    "DOCKER_CERT_PATH",
}
INTERPRETERS = {".py": ["python", "-I", "-B"], ".r": ["Rscript", "--vanilla"]}


def docker_settings():
    binary = shutil.which("docker")
    if not binary:
        return None, None
    # A remote daemon could mount an unrelated host path. Only managed local sockets are supported.
    socket = next(
        (
            candidate
            for candidate in ("/var/run/docker.sock", "/run/codex-docker/docker.sock")
            if Path(candidate).is_socket()
        ),
        None,
    )
    if socket is None:
        return None, None
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in DOCKER_VARS
        and key in {"PATH", "HOME", "XDG_RUNTIME_DIR", "LANG", "DOCKER_CONFIG"}
    }
    # Prevent Docker CLI proxy configuration from injecting network credentials as container env.
    return [binary, "--host", f"unix://{socket}"], env


def docker_info():
    command, env = docker_settings()
    if not command:
        return None
    try:
        process = subprocess.run(
            [*command, "info", "--format", "{{.ServerVersion}}"],
            env=env,
            capture_output=True,
            text=True,
            timeout=4,
            check=True,
        )
        return process.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def capped_run(command, env, seconds, limit=256 * 1024):
    output = bytearray()
    start = perf_counter()
    with subprocess.Popen(
        command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as process:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                time_left = seconds - (perf_counter() - start)
                if time_left <= 0 or not selector.select(time_left):
                    process.kill()
                    raise TimeoutError("container exceeded the wall-time limit")
                chunk = os.read(process.stdout.fileno(), 8192)
                if not chunk:
                    return process.wait(timeout=max(time_left, 0.01)), bytes(output)
                output.extend(chunk)
                if len(output) > limit:
                    process.kill()
                    raise ValueError("container exceeded the captured output budget")


def execute_code(settings, paper, manifest, plan):
    start = perf_counter()
    command, env = docker_settings()
    if not settings.execute_code or not settings.docker_image or not command:
        return CheckResult(
            plan_id=plan.plan_id,
            tool="docker",
            state="blocked",
            reason="Code requires explicit opt-in, a local image, and a local Docker socket",
        )
    if plan.missing:
        return CheckResult(
            plan_id=plan.plan_id, tool="docker", state="blocked", reason="; ".join(plan.missing)
        )
    name = "paper-audit-" + uuid4().hex
    mapped = {f.path: f for f in manifest.files if f.allowed and f.sha256}
    entry = plan.parameters["entry"]
    paths = [entry, *plan.parameters["files"]]
    run_command = None
    try:
        with tempfile.TemporaryDirectory(prefix="paperaudit-") as temporary:
            local = Path(temporary)
            stage = local / "input"
            stage.mkdir()
            stage.chmod(0o755)
            config = local / "docker"
            config.mkdir(mode=0o700)
            env = {**env, "DOCKER_CONFIG": str(config)}
            image = subprocess.run(
                [*command, "image", "inspect", "--format", "{{.Id}}", settings.docker_image],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout.strip()
            inspect = subprocess.run(
                [*command, "image", "inspect", "--format", "{{json .Config.Env}}", image],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout
            import json

            allowed_env = {
                "PATH",
                "LANG",
                "LC_ALL",
                "GPG_KEY",
                "PYTHON_VERSION",
                "PYTHON_SHA256",
                "R_VERSION",
                "R_HOME",
                "R_BASE_VERSION",
                "TZ",
                "LC_CTYPE",
            }
            if any(
                variable.split("=", 1)[0] not in allowed_env
                for variable in (json.loads(inspect) or [])
            ):
                raise ValueError(
                    "local analysis image declares environment variables outside the allowlist"
                )
            for relative in dict.fromkeys(paths):
                original = inside(paper, relative)
                target = inside(stage, relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                for directory in target.parents:
                    if directory == stage:
                        break
                    directory.chmod(0o755)
                if mapped[relative].sha256 != file_digest(original):
                    raise ValueError("authorized source changed before sandbox staging")
                shutil.copyfile(original, target)
                if mapped[relative].sha256 != file_digest(target):
                    raise ValueError("staged source hash differs from inventory")
                target.chmod(0o444)
            interpreter = INTERPRETERS[Path(entry).suffix.casefold()]
            run_command = [
                *command,
                "run",
                "--name",
                name,
                "--rm",
                "--pull=never",
                "--network=none",
                "--ipc=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--user=65534:65534",
                "--cpus=1",
                "--memory=" + settings.sandbox_memory,
                "--memory-swap=" + settings.sandbox_memory,
                "--pids-limit=32",
                "--ulimit",
                "fsize=16777216:16777216",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
                "--tmpfs",
                "/output:rw,noexec,nosuid,nodev,size=16m,mode=1777",
                "--log-driver=none",
                "--workdir=/input",
                "--mount",
                f"type=bind,src={stage},dst=/input,readonly",
                "--entrypoint",
                interpreter[0],
                image,
                *interpreter[1:],
                "/input/" + entry,
            ]
            exit_code, output = capped_run(run_command, env, settings.sandbox_seconds)
            return CheckResult(
                plan_id=plan.plan_id,
                state="executed" if exit_code == 0 else "error",
                tool="docker",
                exit_code=exit_code,
                reason=None if exit_code == 0 else "Container exited with error",
                details={
                    "stdout_stderr": output.decode("utf-8", errors="replace"),
                    "command": run_command[5:],
                    "image": image,
                    "scope": "Program execution; no independent scientific reproduction implied",
                },
                elapsed_seconds=perf_counter() - start,
            )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        reason = (
            str(error) if isinstance(error, (TimeoutError, ValueError)) else type(error).__name__
        )
        return CheckResult(
            plan_id=plan.plan_id,
            state="error",
            tool="docker",
            reason=reason[:200],
            elapsed_seconds=perf_counter() - start,
        )
    finally:
        if run_command:
            try:
                subprocess.run(
                    [*command, "rm", "-f", name], env=env, capture_output=True, timeout=5
                )
            except (OSError, subprocess.SubprocessError):
                pass
