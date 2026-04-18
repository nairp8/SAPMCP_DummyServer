from mcp.server.fastmcp import FastMCP

# WHY app.py exists as a separate file:
# mcp_server.py imports tool modules, and tool modules need
# the FastMCP instance. If mcp lived in mcp_server.py, that
# would create a circular import. app.py is a neutral module
# that neither side imports the other from.
mcp = FastMCP("SAP S/4HANA OData Server")
