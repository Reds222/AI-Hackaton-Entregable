from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import pandas as pd

from .contracts import CheckPlan, FileEntry, Scope
from .inputs import classify
from .sandbox import execute_code
from .storage import file_digest


def decode_rows(output):
    frames = {}
    lines = iter(output.splitlines())
    for line in lines:
        if not line.startswith("OBJECT\t"):
            continue
        _, key, size, types, fields = line.split("\t")
        name = bytes.fromhex(key).decode()
        columns = [bytes.fromhex(encoded).decode() for encoded in fields.split(",")]
        values = []
        for _ in range(int(size)):
            row = next(lines, "")
            if not row.startswith("ROW\t"):
                raise ValueError("Isolated R output is incomplete")
            cells = [
                None if encoded == "-" else bytes.fromhex(encoded).decode()
                for encoded in row.removeprefix("ROW\t").split(",")
            ]
            values.append(
                [
                    float(c) if c is not None and typ == "n" else c
                    for c, typ in zip(cells, types, strict=True)
                ]
            )
        if name in frames:
            raise ValueError("Isolated R object names are ambiguous")
        frames[name] = pd.DataFrame.from_records(values, columns=columns)
    return frames


def decode(path, ctx):
    protocol = Path(__file__).with_name("adapters") / "decode.R"
    with TemporaryDirectory(prefix="paper-audit-r-") as temporary:
        directory = Path(temporary)
        names = ["decode.R", "asset.rdata"]
        copyfile(protocol, directory / names[0])
        copyfile(path, directory / names[1])
        files = [
            FileEntry(
                file_id=name,
                path=name,
                size=(directory / name).stat().st_size,
                sha256=file_digest(directory / name),
                kind=classify(directory / name),
                provenance="isolated R decoder input",
                data_class="unknown",
                allowed=True,
                state="read",
            )
            for name in names
        ]
        manifest = ctx.manifest.model_copy(update={"files": files})
        plan = CheckPlan(
            plan_id="r-decoder",
            claim_id="decoder",
            method="R adapter",
            scope=Scope.CODE,
            input_ids=[],
            parameters={"entry": names[0], "files": [names[1]]},
        )
        settings = ctx.settings.model_copy(
            update={
                "execute_code": True,
                "docker_image": ctx.settings.r_image,
            }
        )
        result = execute_code(settings, directory, manifest, plan)
        if result.state != "executed":
            raise ValueError(f"Isolated R decoder unavailable: {result.reason}")
        frames = decode_rows(result.details["stdout_stderr"])
        return frames, result.details["image"]
