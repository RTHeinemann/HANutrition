"""Synthetic, reproducible baseline/current benchmark; no wall-clock gate."""
import ast
import importlib
import json
import platform
import sqlite3
import statistics
import subprocess
import types
from time import perf_counter
from test_catalog import n, owner


def test_search_before_after(modules,tmp_path):
    catalog=importlib.import_module('hn_unit.catalog')
    source=subprocess.check_output(['git','show','81e94c0:custom_components/hanutrition/catalog.py'],text=True)
    old=next(x for x in ast.walk(ast.parse(source)) if isinstance(x,ast.FunctionDef) and x.name=='catalog_search')
    ns=dict(vars(catalog));exec(compile(ast.Module(body=[old],type_ignores=[]),'<baseline>','exec'),ns)
    results=[]
    for storage in ['memory','file']:
        for size in [100,1000,3000]:
            db=modules.database.NutritionDatabase(':memory:' if storage=='memory' else str(tmp_path/f'{size}.db'),str(tmp_path));db.initialize()
            try:
                s=owner(db);b=owner(db,'bob');hidden=set()
                transaction=importlib.import_module('hn_unit.storage').transaction
                with transaction(db.get_connection()):
                    for i in range(size):
                        private=i%4==1;public=i%4>=2
                        f,_=db.create_food.__wrapped__(db,None if public else b if private else s,('Hidden' if private else 'Synthetic')+f' {i:05}',{'protein':n(16)},visibility='public_import' if public else 'private',provider='synthetic' if public else None,license='test-only' if public else None,metadata={'barcode':f'{i:013}'})
                        if private:hidden.add(f)
                for implementation,search in [('before',types.MethodType(ns['catalog_search'],db)),('after',db.catalog_search)]:
                    for query in ['',f'{size-1:013}','No matching name']:
                        sql=[];db.get_connection().set_trace_callback(sql.append)
                        result=search(s,query,limit=50);db.get_connection().set_trace_callback(None)
                        assert not hidden & {x['food_id'] for x in result['candidates']}
                        latencies=[]
                        for _ in range(3):
                            start=perf_counter();search(s,query,limit=50);latencies.append(round((perf_counter()-start)*1000,3))
                        if implementation=='after':assert len(sql)<20
                        results.append(dict(sqlite_page_bytes=db.get_connection().execute('PRAGMA page_size').fetchone()[0]*db.get_connection().execute('PRAGMA page_count').fetchone()[0],storage=storage,size=size,implementation=implementation,query=query,sql=len(sql),median_ms=statistics.median(latencies),samples_ms=latencies,count=result['count']))
            finally:db.close()
    report=dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version,machine=platform.machine(),repetitions=3,cache='warm connection, same synthetic database',results=results)
    print('P15_BENCHMARK='+json.dumps(report,sort_keys=True))
