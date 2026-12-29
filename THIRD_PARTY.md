# Data and third-party software

The project's own work in v1.0.2 is source-available under the [MIT + NO CLAUDE License, MITNC-1.0](LICENSE) (`LicenseRef-MITNC-1.0`). The [v1.0.1 release](https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.1/LICENSE) retains its original MIT grant. Third-party software, data and trademarks remain subject to their respective terms. This project is independent of Valve.

## Map inputs

Third-Party Assets Notice:
Counter-Strike 2 is a trademark of Valve Corporation. This repository does NOT
redistribute Valve game assets, VPK files, compiled map binaries, or proprietary
game content. Map navigation and triangulated visibility geometry are downloaded
at runtime via the MIT-licensed `awpy` toolchain or extracted locally by the user
from their own licensed copy of Counter-Strike 2.

Map setup reads an existing cache or downloads three pinned artifacts from [Awpy Data, build 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955). The map inputs remain subject to [the upstream game asset notice](https://github.com/pnxenopoulos/awpy-data#licensing). The cover is an illustration. The screenshot shows the tool's own visualization.

The parameter bank contains aggregate statistics. Route records and visibility samples are measurements made for the calculator. Match recordings and raw player histories are not bundled.

## Re-jump measurements

The calculator groups measured percentages from the two published tables in [zer0k-z, Bunnyhopping in CS2](https://github.com/zer0k-z/cs2-movement-issue-bhop/blob/58e80d1f462dcf31d14ca7b02847e72b3cb421bc/README.md#in-game-verification). The final 2 hu durations use the [constant-gravity derivation](https://github.com/zer0k-z/cs2-movement-issue-bhop/blob/58e80d1f462dcf31d14ca7b02847e72b3cb421bc/appendix.md#time-spent-in-the-last-2-units). The author’s work is separate from this project's license. No external code or figures from the study are bundled.

The five crossing-time ranges come from the calculator project's own 60 dedicated-server trials on Mirage. They were measured independently of the published percentages.

## Windows runtime

See `versions.json` in the Windows package for exact versions. Python's license and included notices are in `runtime/LICENSE.txt`. The application uses the Python runtime distributed with the package. The Python software and the Microsoft runtime components included with it retain their respective terms.

- [Awpy](https://github.com/pnxenopoulos/awpy/tree/awpy-python-v3.7.0) · [MIT](licenses/awpy.txt)
- [demoparser2](https://github.com/LaihoE/demoparser/tree/v0.42.2) · [upstream MIT text](licenses/demoparser2.txt)
- The remaining Python packages retain their upstream license files and notices under the corresponding `*.dist-info` directories in `runtime/Lib/site-packages/` and `demo_lib/`. These include NumPy, Polars, PyYAML, Pydantic, Rich, Typer, pandas, PyArrow, python-dateutil, tqdm and tzdata.

The portable distribution omits development headers, dependency test suites and installation metadata that refer to the build environment. The source tree contains no third-party Python runtime.
