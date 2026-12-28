import os
import psycopg
from psycopg.rows import dict_row

def connect():
    return psycopg.connect(
        host=os.getenv('PGHOST', 'db'), port=int(os.getenv('PGPORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'imagebatch'), user=os.getenv('PGUSER', 'imagebatch'),
        password=os.environ['PGPASSWORD'], row_factory=dict_row, connect_timeout=5)

def rows(sql, args=()):
    with connect() as c:
        return c.execute(sql, args).fetchall()

def execute(sql, args=()):
    with connect() as c:
        return c.execute(sql, args).rowcount
