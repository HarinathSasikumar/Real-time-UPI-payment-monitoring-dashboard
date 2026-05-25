"""
db_shim.py — Lightweight in-memory MongoDB-compatible shim
Used automatically when MongoDB is unavailable (demo / no-install mode).
Supports: insert_one, find_one, find, count_documents, update_one,
          aggregate (basic $match/$group), create_index, sort, skip, limit.
"""
import copy
import threading
import uuid
from datetime import datetime, timezone


class ObjectId(str):
    """Minimal ObjectId replacement."""
    def __new__(cls, val=None):
        return str.__new__(cls, val or str(uuid.uuid4()).replace('-', '')[:24])


class Cursor:
    def __init__(self, docs):
        self._docs  = list(docs)
        self._skip  = 0
        self._limit = None
        self._sort_key   = None
        self._sort_order = 1

    def sort(self, key, order=-1):
        if isinstance(key, list):
            key, order = key[0]
        self._sort_key   = key
        self._sort_order = order
        return self

    def skip(self, n):
        self._skip = n
        return self

    def limit(self, n):
        self._limit = n
        return self

    def __iter__(self):
        docs = self._docs
        if self._sort_key:
            reverse = self._sort_order == -1
            docs = sorted(docs, key=lambda d: d.get(self._sort_key) or '', reverse=reverse)
        docs = docs[self._skip:]
        if self._limit:
            docs = docs[:self._limit]
        return iter(docs)

    def __len__(self):
        return len(list(self.__iter__()))


class InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class Collection:
    def __init__(self):
        self._docs = {}          # id -> doc
        self._lock = threading.Lock()

    def _match(self, doc, query):
        """Evaluate a simple MongoDB filter dict against a document."""
        for key, val in query.items():
            if key == '$and':
                if not all(self._match(doc, sub) for sub in val):
                    return False
            elif key == '$or':
                if not any(self._match(doc, sub) for sub in val):
                    return False
            elif isinstance(val, dict):
                # Operators: $gte, $lte, $gt, $lt, $in, $ne
                dval = self._get_nested(doc, key)
                for op, opval in val.items():
                    if op == '$gte' and not (dval is not None and dval >= opval): return False
                    if op == '$lte' and not (dval is not None and dval <= opval): return False
                    if op == '$gt'  and not (dval is not None and dval >  opval): return False
                    if op == '$lt'  and not (dval is not None and dval <  opval): return False
                    if op == '$in'  and dval not in opval:                        return False
                    if op == '$ne'  and dval == opval:                            return False
            else:
                if self._get_nested(doc, key) != val:
                    return False
        return True

    @staticmethod
    def _get_nested(doc, key):
        parts = key.split('.')
        cur   = doc
        for p in parts:
            if not isinstance(cur, dict):
                return None
            cur = cur.get(p)
        return cur

    def insert_one(self, doc):
        doc = copy.deepcopy(doc)
        oid = ObjectId()
        doc['_id'] = oid
        with self._lock:
            self._docs[str(oid)] = doc
        return InsertResult(oid)

    def find_one(self, query=None):
        query = query or {}
        with self._lock:
            for doc in self._docs.values():
                if self._match(doc, query):
                    return copy.deepcopy(doc)
        return None

    def find(self, query=None):
        query = query or {}
        with self._lock:
            matched = [copy.deepcopy(d) for d in self._docs.values() if self._match(d, query)]
        return Cursor(matched)

    def count_documents(self, query=None):
        query = query or {}
        with self._lock:
            return sum(1 for d in self._docs.values() if self._match(d, query))

    def update_one(self, query, update, upsert=False):
        with self._lock:
            for oid, doc in self._docs.items():
                if self._match(doc, query):
                    if '$set' in update:
                        doc.update(update['$set'])
                    if '$addToSet' in update:
                        for k, v in update['$addToSet'].items():
                            lst = doc.setdefault(k, [])
                            if v not in lst:
                                lst.append(v)
                    self._docs[oid] = doc
                    return
            if upsert:
                new_doc = {**query}
                if '$set' in update:
                    new_doc.update(update['$set'])
                self.insert_one(new_doc)

    def create_index(self, keys, unique=False):
        # No-op for shim — uniqueness enforced at application level
        pass

    def aggregate(self, pipeline):
        """Support basic $match + $group pipelines."""
        docs = list(self._docs.values())
        results = []
        for stage in pipeline:
            if '$match' in stage:
                docs = [d for d in docs if self._match(d, stage['$match'])]
            elif '$group' in stage:
                groups = {}
                gspec  = stage['$group']
                id_field = gspec.get('_id')
                for doc in docs:
                    # Resolve group key
                    if isinstance(id_field, str) and id_field.startswith('$'):
                        key = self._get_nested(doc, id_field[1:])
                    else:
                        key = id_field
                    if key not in groups:
                        groups[key] = {'_id': key}
                    g = groups[key]
                    for out_field, expr in gspec.items():
                        if out_field == '_id':
                            continue
                        if isinstance(expr, dict):
                            op, field_ref = list(expr.items())[0]
                            val = self._get_nested(doc, field_ref.lstrip('$')) if isinstance(field_ref, str) and field_ref.startswith('$') else field_ref
                            if val is None:
                                val = 0
                            if op == '$sum':
                                g[out_field] = g.get(out_field, 0) + (val if isinstance(val, (int, float)) else 1)
                            elif op == '$count':
                                g[out_field] = g.get(out_field, 0) + 1
                docs   = list(groups.values())
                results = docs
        return results if results else docs


class Database:
    def __init__(self, name):
        self.name = name
        self._cols = {}

    def __getitem__(self, name):
        if name not in self._cols:
            self._cols[name] = Collection()
        return self._cols[name]


class ShimClient:
    def __init__(self):
        self._dbs = {}

    def __getitem__(self, name):
        if name not in self._dbs:
            self._dbs[name] = Database(name)
        return self._dbs[name]

    def server_info(self):
        return {'version': '0.0.1-shim'}
