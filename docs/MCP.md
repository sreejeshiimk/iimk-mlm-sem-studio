# MCP server (optional)

`mcp_server.py` exposes **approved, exported** results to a Model Context Protocol client. It uses the official MCP Python SDK (`mcp` 2.3.0,
`MCPServer`) over stdio. MCP only transports context and authorised calls; it is not a statistical estimator.

## Setup
1. In the studio: Results & export → **Project JSON** → save it into a folder, e.g. `mcp_results/` (file name = project id, e.g. `konkan.json`).
2. Configure and start:
```bash
export IIMK_MCP_RESULTS_DIR=/path/to/mcp_results
python mcp_server.py            # stdio transport
```
3. In an MCP client (e.g. Claude Desktop) add a stdio server with command `python` and argument `/path/to/mcp_server.py`, with the environment variable above.

## Tools
| Tool | Access | Input → output |
|---|---|---|
| `list_projects` | read | → project ids, names, result counts |
| `list_results` | read | project_id → result ids, analysis type, engine |
| `get_verified_result` | read | project_id, result_id → numerical output, warnings, provenance (no raw data) |
| `inspect_dataset_schema` | read | project_id → dataset versions (columns, rows, SHA-256) and preprocessing log, no values |
| `validate_model_spec` | read | lavaan syntax + column names (+ two_level) → valid / problems (never runs the model) |
| `get_statistical_definition` | read | term → definition |
| `fit_cfa` | **write/compute, off by default** | dataset_id (CSV in `IIMK_MCP_DATA_DIR`), syntax, estimator → CFA results |

`fit_cfa` is registered only when the administrator sets `IIMK_MCP_ENABLE_FIT=1` and `IIMK_MCP_DATA_DIR`; the client's own approval prompt is
the per-call confirmation.

## Security
* IDs must match `^[A-Za-z0-9_.-]{1,80}$`; files are resolved inside the configured folders (no path traversal, no absolute paths).
* Model syntax passes the same validator as the studio (no function calls or R code).
* Tool errors carry codes: `CONFIG`, `INVALID_ID`, `INVALID_ARGUMENT`, `INVALID_SYNTAX`, `NOT_FOUND`, `ENGINE_ERROR`, `INTERNAL`.
* Audit log (`IIMK_MCP_AUDIT_LOG`, default `<results>/mcp_audit.log`): time, tool, id arguments, status and error class; never syntax, data or keys.
* Treat everything an AI client sends as untrusted input; the server grants no file-system, shell or network access.
* Revocation: stop the server or remove a project file from the results folder.
