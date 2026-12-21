"""Reproducible synthetic local search measurement, no hard latency threshold.

Run: .venv/bin/pytest -q -s tests/test_catalog_p14e_benchmark.py
The printed JSON contains aggregate timings/counts only, never SQL or user data.
"""
import asyncio
import json
import platform
import sqlite3
import statistics
from time import perf_counter
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock


def test_catalog_search_synthetic_scaling(modules,tmp_path):
    async def run(size):
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        try:
            a=await rt.worker(rt.db.create_subject);b=await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,'benchmark','human',a,{'foods:read'})
            from importlib import import_module
            transaction=import_module('hn_unit.storage').transaction
            hidden=set()
            def seed():
                with transaction(rt.db.get_connection()):
                    for i in range(size):
                        private=i%4==1;public=i%4>=2
                        food,_=rt.db.create_food.__wrapped__(rt.db,None if public else b if private else a,('Hidden' if private else 'Synthetic')+f' {i:05}',{'protein':dict(value=16,unit='g',definition='protein',status='known')},visibility='public_import' if public else 'private',provider='synthetic' if public else None,license='test-only' if public else None)
                        if private:hidden.add(food)
                c=rt.db.get_connection()
                return dict(rows=c.execute('SELECT COUNT(*) FROM foods').fetchone()[0],sqlite_page_bytes=c.execute('PRAGMA page_size').fetchone()[0]*c.execute('PRAGMA page_count').fetchone()[0])
            state=await rt.worker(seed)
            hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))))
            samples=[]
            for limit in [10,50,200]:
                queries=[0]
                def trace(_):queries[0]+=1
                await rt.worker(lambda:rt.db.get_connection().set_trace_callback(trace))
                try:result=await rt.catalog.execute(hass,NS(user_id='benchmark'),a,'search',query='',limit=limit)
                finally:await rt.worker(lambda:rt.db.get_connection().set_trace_callback(None))
                data=result['data'];assert data['count']==size*3//4
                assert len(data['candidates'])==min(limit,data['count'])
                assert not hidden & {item['food_id'] for item in data['candidates']}
                latencies=[]
                for _ in range(3):
                    start=perf_counter();await rt.catalog.execute(hass,NS(user_id='benchmark'),a,'search',query='',limit=limit);latencies.append((perf_counter()-start)*1000)
                samples.append(dict(limit=limit,sql_statements=queries[0],median_ms=round(statistics.median(latencies),3),samples_ms=[round(value,3) for value in latencies],returned=len(data['candidates']),count=data['count']))
            for query in ['Hidden',next(iter(hidden))]:
                data=(await rt.catalog.execute(hass,NS(user_id='benchmark'),a,'search',query=query,limit=10))['data']
                assert data==dict(candidates=[],count=0,has_more=False)
            return dict(synthetic_foods=size,private_own=size//4,private_foreign=size//4,public=size//2,**state,samples=samples,foreign_private_result_count=0)
        finally:await rt.close()
    results=[asyncio.run(run(size)) for size in [100,1000,3000]]
    print('P14E_BENCHMARK='+json.dumps(dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version,machine=platform.machine(),storage='isolated SQLite :memory:',repetitions=3,transport='internal CatalogService; synthetic HA auth double',results=results),sort_keys=True))
