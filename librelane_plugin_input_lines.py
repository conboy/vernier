# SPDX-License-Identifier: Apache-2.0
"""LibreLane plugin: place the input delay lines as blocks (see odb_input_lines.py for why and how).

LibreLane imports every librelane_plugin_* module of the directory it runs in.  The "meta" block in
src/config.json runs this step right before the first global placement."""
import os
from decimal import Decimal

from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class PlaceInputLines(OdbpyStep):
    id = "Project.PlaceInputLines"
    name = "Place the Input Delay Lines"

    config_vars = [
        Variable("INPUT_LINE_BLOCKS", dict[str, tuple[Decimal, Decimal]], "Instance prefix of each input line and the lower left corner of its block.", units="µm"),
    ]

    def get_script_path(self):
        return os.path.join(HERE, "odb_input_lines.py")

    def get_command(self):
        cmd = super().get_command()
        for name, (x, y) in self.config["INPUT_LINE_BLOCKS"].items():
            cmd += ["--line", name, str(x), str(y)]
        return cmd
