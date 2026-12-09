import os
import threading
import time
from dataclasses import dataclass

import requests
from flask import Flask, Response, jsonify, request

app = Flask(__name__)
lock = threading.Lock()


@dataclass
class Instance:
    host: str
    port: int
    available: bool = False

    @property
    def url(self):
        return f'http://{self.host}:{self.port}'


pool = [Instance(host, int(port)) for host, port in
        (entry.rsplit(':', 1) for entry in os.getenv('INSTANCES', '127.0.0.1:5001,127.0.0.1:5002,127.0.0.1:5003').split(',') if entry)]
request_number = 0


def check_health(instance):
    try:
        with requests.get(instance.url + '/health', timeout=1, allow_redirects=False) as response:
            available = response.status_code == 200
    except requests.RequestException:
        available = False
    with lock:
        # Проверяем тот же объект: адрес могли удалить и добавить заново.
        if any(item is instance for item in pool):
            instance.available = available


def health_loop():
    while True:
        with lock:
            snapshot = list(pool)
        for instance in snapshot:
            check_health(instance)
        time.sleep(5)


def choose_instance():
    global request_number
    with lock:
        active = [instance for instance in pool if instance.available]
        if not active:
            return None
        instance = active[request_number % len(active)]
        request_number += 1
        return instance


@app.get('/instances')
def list_instances():
    with lock:
        return jsonify([{'host': i.host, 'port': i.port, 'available': i.available} for i in pool])


@app.post('/instances')
def add_instance():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(error='JSON object required'), 400
    host = body.get('host')
    port = body.get('port')
    if (not isinstance(host, str) or not host or not all(c.isascii() and (c.isalnum() or c in '.-') for c in host)
            or not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535):
        return jsonify(error='valid host and integer port required'), 400
    with lock:
        if any(i.host == host and i.port == port for i in pool):
            return jsonify(error='instance already exists'), 409
        instance = Instance(host, port)
        pool.append(instance)
    check_health(instance)
    with lock:
        return jsonify(host=host, port=port, available=instance.available), 201


@app.delete('/instances/<host>:<int:port>')
def remove_instance(host, port):
    with lock:
        for i, instance in enumerate(pool):
            if instance.host == host and instance.port == port:
                del pool[i]
                return '', 204
    return jsonify(error='instance not found'), 404


HOP_HEADERS = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer', 'transfer-encoding', 'upgrade'}
METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD']


@app.route('/', defaults={'path': ''}, methods=METHODS, provide_automatic_options=False)
@app.route('/<path:path>', methods=METHODS, provide_automatic_options=False)
def proxy(path):
    instance = choose_instance()
    if instance is None:
        return jsonify(error='no available instances'), 503
    excluded = HOP_HEADERS | {'host', 'content-length'} | {h.strip().lower() for h in request.headers.get('Connection', '').split(',')}
    headers = {k: v for k, v in request.headers.items() if k.lower() not in excluded}
    url = instance.url + request.path
    if request.query_string:
        url += '?' + request.query_string.decode('latin-1')
    try:
        with requests.request(request.method, url, data=request.get_data(), headers=headers,
                              timeout=(1, 5), allow_redirects=False, stream=True) as upstream:
            excluded = HOP_HEADERS | {'content-length'} | {h.strip().lower() for h in upstream.headers.get('Connection', '').split(',')}
            response_headers = [(k, v) for k in upstream.raw.headers for v in upstream.raw.headers.getlist(k) if k.lower() not in excluded]
            return Response(upstream.raw.read(decode_content=False), status=upstream.status_code, headers=response_headers)
    except (requests.RequestException, OSError):
        # Не повторяем POST: сервис мог уже сохранить изменение.
        with lock:
            instance.available = False
        return jsonify(error='upstream unavailable'), 502


if __name__ == '__main__':
    threading.Thread(target=health_loop, daemon=True, name='health-check').start()
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', '8000')), debug=False, threaded=True)
