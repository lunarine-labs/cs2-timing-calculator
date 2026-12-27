# Data and third-party software

The calculator code is distributed under the [MIT license](LICENSE). This project is independent of Valve.

## Map inputs

Third-Party Assets Notice:
Counter-Strike 2 is a trademark of Valve Corporation. This repository does NOT
redistribute Valve game assets, VPK files, compiled map binaries, or proprietary
game content. Map navigation and triangulated visibility geometry are downloaded
at runtime via the MIT-licensed `awpy` toolchain or extracted locally by the user
from their own licensed copy of Counter-Strike 2.

Map setup reads an existing cache or downloads three pinned artifacts from [Awpy Data, build 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955). The map inputs remain subject to [the upstream game asset notice](https://github.com/pnxenopoulos/awpy-data#licensing). The cover is an illustration. The screenshot shows the tool's own visualization.

The parameter bank contains aggregate statistics. Route records and visibility samples are measurements made for the calculator. Match recordings and raw player histories are not bundled.

## Windows runtime

See `versions.json` in the Windows package for exact versions. Python's license and included notices are in `runtime/LICENSE.txt`. The application uses the Python runtime distributed with the package. The Python software and the Microsoft runtime components included with it retain their respective terms.

- [Awpy](https://github.com/pnxenopoulos/awpy/tree/awpy-python-v3.7.0) · [MIT](licenses/awpy.txt)
- [demoparser2](https://github.com/LaihoE/demoparser/tree/v0.42.2) · [upstream MIT text](licenses/demoparser2.txt)
- The remaining Python packages retain their upstream license files and notices under the corresponding `*.dist-info` directories in `runtime/Lib/site-packages/` and `demo_lib/`. These include NumPy, Polars, PyYAML, Pydantic, Rich, Typer, pandas, PyArrow, python-dateutil, tqdm and tzdata.

The portable distribution omits development headers, dependency test suites and installation metadata that refer to the build environment. The source tree contains no third-party Python runtime.
