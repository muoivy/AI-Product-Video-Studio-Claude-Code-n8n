"""Register optional MCP in project scope. No API credentials included."""
from pathlib import Path
import json,sys
root=Path(__file__).resolve().parent
p=root/'.mcp.json'
if p.exists():raise SystemExit('.mcp.json exists; preserve and merge manually.')
try:import mcp
except ImportError:raise SystemExit('Install requirements-mcp.txt in the dedicated venv first.')
p.write_text(json.dumps({'mcpServers':{'product-video-supervisor':{'type':'stdio','command':sys.executable,'args':[str(root/'mcp_server.py')]}}},indent=2)+'\n',encoding='utf-8')
print('Created .mcp.json. Open Claude Code in this directory and review project MCP permissions.')
