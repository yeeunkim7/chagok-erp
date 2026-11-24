"""Real stdio MCP transport, with HTTP and credentials replaced in the child."""
import json
from pathlib import Path
import sys
import unittest

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parent
CHILD = '''
import asyncio, io, json
from unittest.mock import patch
import local_api, server
TENANT='11111111-1111-4111-8111-111111111111'
TOKEN='A'*43
payload=dict(tenantId=TENANT,asOf='2026-11-04',allocationState='CURRENT',
 invoiceCount=1,paymentCount=1,activeAllocationLineCount=1,
 invoiceAmount='100000',allocatedAmount='40000',outstandingAmount='60000',
 overdueAmount='0',paymentAmount='40000',unallocatedAmount='0',accessToken=TOKEN)
def opened(request, timeout):
 assert request.full_url=='http://127.0.0.1:8080/api/v1/tenants/'+TENANT+'/receivables/summary?asOf=2026-11-04'
 assert request.get_method()=='GET' and timeout==10
 return io.BytesIO(json.dumps(payload).encode())
with patch.object(local_api.Path,'read_text',return_value=json.dumps(dict(tenant_id=TENANT,access_token=TOKEN))), patch.object(local_api,'build_opener') as opener:
 opener.return_value.open.side_effect=opened
 asyncio.run(server.main())
'''

class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_initialize_list_call_and_invalid_input(self):
        params = StdioServerParameters(command=sys.executable, args=['-c', CHILD], cwd=ROOT)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=10) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual([t.name for t in tools], ['chagok_receivables_summary'])
                self.assertFalse(tools[0].input_schema['additionalProperties'])
                good = await session.call_tool(tools[0].name, {'as_of':'2026-11-04'})
                self.assertFalse(good.is_error)
                self.assertEqual(good.structured_content['summary']['outstandingAmount'], '60000')
                self.assertNotIn('A'*43, json.dumps(good.structured_content))
                bad = await session.call_tool(tools[0].name, {'as_of':'2026-02-30'})
                self.assertEqual(bad.structured_content['status'], 'INVALID_DATE')
                extra = await session.call_tool(tools[0].name, {'as_of':'2026-11-04','tenant_id':'other'})
                self.assertEqual(extra.structured_content['status'], 'INVALID_ARGUMENTS')

if __name__ == '__main__':
    unittest.main()
