"""Canonical values and versioned structural contracts; no source repairs."""
from contextlib import closing
from datetime import date
from pathlib import Path
import re
import sqlite3

IMMUTABLE=('food_revisions','food_nutrients','food_portions','diary_entry_revisions',
           'diary_snapshot_nutrients','goal_revisions','goal_values','audit_events','basis_confirmations')
DATES={'meals':('meal_date',),'diary_meals':('local_date',),'diary_entry_revisions':('local_date',),
       'goal_revisions':('valid_from','valid_until'),'day_status':('local_date',)}


def canonical_date(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value) or date.fromisoformat(value).isoformat()!=value:
        raise ValueError('Noncanonical local date; expected YYYY-MM-DD')
    return value


def execute_sql(c,text):
    buffer=''
    for line in text.splitlines(True):
        buffer+=line
        if sqlite3.complete_statement(buffer):
            c.execute(buffer);buffer=''
    if buffer.strip(): raise ValueError('Incomplete schema contract')


def protections(c):
    c.execute('CREATE TABLE IF NOT EXISTS basis_confirmations(revision_id TEXT PRIMARY KEY REFERENCES food_revisions(id), actor_id TEXT NOT NULL, evidence TEXT NOT NULL, origin_revision TEXT NOT NULL REFERENCES food_revisions(id))')
    for table in IMMUTABLE:
        for action in ('UPDATE','DELETE'):
            c.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable history'); END")
        keys=[]
        primary=[r[1] for r in sorted(c.execute(f'PRAGMA table_info({table})'),key=lambda r:r[5]) if r[5]]
        if primary: keys.append(primary)
        for index in c.execute(f'PRAGMA index_list({table})').fetchall():
            if index[2]: keys.append([r[2] for r in c.execute(f'PRAGMA index_info("{index[1]}")')])
        checks=['EXISTS(SELECT 1 FROM '+table+' old WHERE '+' AND '.join(f'old.{field}=NEW.{field}' for field in key)+')' for key in keys]
        if checks:
            c.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_INSERT BEFORE INSERT ON {table} WHEN {' OR '.join(checks)} BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END")
    for table,fields in DATES.items():
        for action in ('INSERT','UPDATE'):
            bad=' OR '.join(f"(NEW.{field} IS NOT NULL AND (length(NEW.{field})!=10 OR substr(NEW.{field},1,4)='0000' OR NEW.{field} NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.{field},'+0 days') IS NULL OR date(NEW.{field},'+0 days')!=NEW.{field}))" for field in fields)
            c.execute(f"CREATE TRIGGER IF NOT EXISTS canonical_{table}_{action} BEFORE {action} ON {table} WHEN {bad} BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END")


def tokens(sql):
    parts=re.findall(r"--[^\n]*|/\*[\s\S]*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]",sql)
    return [t if t.startswith(("'",'"')) else t.lower() for t in parts if not t.startswith(('--','/*'))]


def sql_tokens(sql):
    return '|'.join(tokens(sql))


def _checks(sql):
    parts=tokens(sql);result=[]
    for i,token in enumerate(parts[:-1]):
        if token!='check' or parts[i+1]!='(':continue
        start=i+2;end=start;level=1
        while level and end<len(parts):
            if parts[end]=='(':level+=1
            elif parts[end]==')':level-=1
            end+=1
        result.append('|'.join(parts[start:end-1]))
    return sorted(result)


def _tables(c):
    return {r[0]:r[1] for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _signature(c,table):
    columns=sorted(tuple(r)[1:] for r in c.execute(f'PRAGMA table_info({table})'))
    fks=sorted(tuple(r)[1:] for r in c.execute(f'PRAGMA foreign_key_list({table})'))
    unique=sorted(set((tuple((r[2] or '<expression>',r[3],r[4] or '') for r in c.execute(f'PRAGMA index_xinfo("{i[1]}")') if r[5]),i[4]) for i in c.execute(f'PRAGMA index_list({table})').fetchall() if i[2]))
    sql=_tables(c)[table]
    modifiers=[t for t in tokens(sql) if t in ('collate','deferrable','deferred')]
    return columns,fks,unique,_checks(sql),modifiers


def validate_structure(c,version):
    if version not in (3,4,5):return
    with closing(sqlite3.connect(':memory:')) as reference:
        execute_sql(reference,Path(__file__).with_name('schema_history').joinpath('v3.sql' if version==3 else 'v4.sql').read_text())
        if version==5: execute_sql(reference,Path(__file__).with_name('schema_history').joinpath('catalog_v5.sql').read_text())
        actual=_tables(c)
        for table in _tables(reference):
            if table not in actual or _signature(c,table)!=_signature(reference,table):
                raise ValueError('Incompatible database table structure: '+table)
        normalize=sql_tokens
        triggers={r[0]:normalize(r[1]) for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'")}
        for name,sql in reference.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"):
            if triggers.get(name)!=normalize(sql):
                raise ValueError('Missing/incompatible protection trigger: '+name)


def validate_dates(c):
    for table,fields in DATES.items():
        for field in fields:
            for row in c.execute(f'SELECT {field} FROM {table} WHERE {field} IS NOT NULL'):
                canonical_date(row[0])
