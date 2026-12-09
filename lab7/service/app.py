import logging
import os
import threading
import time

import psycopg
from flask import Flask, jsonify

app = Flask(__name__)
INSTANCE_ID = os.getenv('INSTANCE_ID', 'instance-1')
PORT = int(os.getenv('PORT', '5001'))
STATE_MODE = os.getenv('STATE_MODE', 'db')
ENABLE_JOBS = os.getenv('ENABLE_JOBS', '1') == '1'
JOB_KEY = 7001
INTERVAL = 10
visits = 0
visits_lock = threading.Lock()
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
log = logging.getLogger('lab7.job')


def connect():
    return psycopg.connect(host=os.getenv('DB_HOST', '127.0.0.1'),
                           port=int(os.getenv('DB_PORT', '5432')),
                           dbname=os.getenv('DB_NAME', 'lab7'),
                           user=os.getenv('DB_USER', 'lab7'),
                           password=os.getenv('DB_PASSWORD', 'lab7'),
                           connect_timeout=2)


@app.get('/health')
def health():
    if STATE_MODE == 'db' or ENABLE_JOBS:
        try:
            with connect() as conn:
                conn.execute('SELECT 1')
        except psycopg.Error:
            return jsonify(status='unavailable', instance_id=INSTANCE_ID), 503
    return jsonify(status='ok', instance_id=INSTANCE_ID)


@app.get('/process')
def process():
    return jsonify(instance_id=INSTANCE_ID)


@app.route('/visits', methods=['GET', 'POST'])
def visit():
    global visits
    from flask import request
    if STATE_MODE == 'memory':
        with visits_lock:
            if request.method == 'POST':
                visits += 1
            value = visits
    else:
        with connect() as conn:
            if request.method == 'POST':
                row = conn.execute("UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value").fetchone()
            else:
                row = conn.execute("SELECT value FROM counters WHERE name = 'visits'").fetchone()
            if row is None:
                return jsonify(error='counter not initialized'), 500
            value = row[0]
    return jsonify(instance_id=INSTANCE_ID, visits=value)


def run_job(slot):
    # При успехе транзакция фиксируется, при ошибке откатывается; соединение закрывается.
    with connect() as conn:
        acquired = conn.execute('SELECT pg_try_advisory_xact_lock(%s)', (JOB_KEY,)).fetchone()[0]
        if not acquired:
            log.info('%s slot=%s skip: lock held', INSTANCE_ID, slot)
            return
        if conn.execute('SELECT 1 FROM job_runs WHERE slot = %s', (slot,)).fetchone():
            log.info('%s slot=%s skip: already executed', INSTANCE_ID, slot)
            return
        # Учебная задача записывает событие в транзакции без внешних эффектов.
        conn.execute('INSERT INTO job_runs(slot, instance_id, started_at) VALUES (%s, %s, clock_timestamp())', (slot, INSTANCE_ID))
    log.info('%s slot=%s executed', INSTANCE_ID, slot)


def job_loop():
    last_slot = None
    while True:
        now = time.time()
        slot = int(now) // INTERVAL * INTERVAL
        if slot != last_slot:
            try:
                run_job(slot)
                last_slot = slot
            except psycopg.Error:
                log.exception('%s slot=%s database error', INSTANCE_ID, slot)
                time.sleep(1)
                continue
        time.sleep(max(0.05, slot + INTERVAL - time.time()))


if __name__ == '__main__':
    if STATE_MODE not in ('memory', 'db'):
        raise ValueError('STATE_MODE must be memory or db')
    if ENABLE_JOBS:
        threading.Thread(target=job_loop, daemon=True, name='periodic-job').start()
    app.run(host='0.0.0.0', port=PORT, debug=False, threaded=True)
