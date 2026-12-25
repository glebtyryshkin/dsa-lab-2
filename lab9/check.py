import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import UUID


def post(path, code, **data):
    req = Request('http://127.0.0.1:8000/orders' + path,
                  json.dumps(data).encode(), {'Content-Type': 'application/json'})
    try:
        res = urlopen(req, timeout=5)
    except HTTPError as exc:
        res = exc
    assert res.code == code, (res.code, res.read())
    print(path, code)
    return json.load(res)


def gauge():
    lines = urlopen('http://127.0.0.1:8000/metrics').read().decode().splitlines()
    return float(next(s.split()[1] for s in lines if s.startswith('orders_in_progress ')))


before = gauge()
ids = []
for drink, qty, total in [('cappuccino', 2, 440), ('tea', 1, 120),
                          ('espresso', 10, 1500), ('tea', 3, 360),
                          ('espresso', 1, 150)]:
    obj = post('', 201, drink=drink, quantity=qty)
    assert UUID(obj['id']).version == 4
    assert obj == dict(id=obj['id'], drink=drink, quantity=qty,
                       total=total, status='in_progress')
    ids.append(obj['id'])
assert len(set(ids)) == 5 and gauge() == before + 5
for uid in ids[:3]:
    assert post('/' + uid + '/complete', 200)['status'] == 'completed'
post('/' + ids[0] + '/complete', 409)
post('/missing/complete', 404)
for drink, qty in [('tea', 0), ('tea', 11), ('milk', 1)]:
    post('', 422, drink=drink, quantity=qty)
assert gauge() == before + 2
print('orders_in_progress', gauge())
