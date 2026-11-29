import csv
import io
import os
import re
from pathlib import Path

import psycopg
from flask import Flask, Response, current_app, g, request, send_file, session
from flask.json.provider import DefaultJSONProvider
from flask_restful import Api, Resource
from psycopg.rows import dict_row
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from . import atlas, read, sets

PREFIX = "/api/v1"
GO = r"GO:\d{7}"
ACCESSION = r"[A-Z0-9]{6}(?:[A-Z0-9]{4})?"
ASPECTS = ("MF", "BP", "CC")
MISSING_HASH = generate_password_hash("invalid-user")


class ISOJSON(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return DefaultJSONProvider.default(value)


class Problem(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def error(status, code, message):
    return {"error": {"code": code, "message": message}}, status


class JsonApi(Api):
    def handle_error(self, exc):
        if isinstance(exc, Problem):
            body, status = error(exc.status, exc.code, exc.message)
            return self.make_response(body, status)
        if isinstance(exc, HTTPException):
            body, status = error(exc.code, exc.name.lower().replace(" ", "_"), exc.description)
            return self.make_response(body, status, {key: value for key, value in exc.get_headers() if key == "Allow"})
        raise exc


def db():
    if "conn" not in g:
        g.conn = psycopg.connect(g.database_url, row_factory=dict_row)
        if request.method in ("GET", "HEAD"):
            g.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    return g.conn


def invalid(message):
    raise Problem(400, "invalid_parameter", message)


def not_found(message="找不到请求的记录。"):
    raise Problem(404, "not_found", message)


def parameter(name, limit=80, pattern=None, choices=None, transform=str.strip, required=False, default=None):
    raw = request.args.get(name)
    if raw is None or not raw.strip():
        if required:
            invalid(f"必须提供 {name}。")
        return default
    value = transform(raw.strip())
    if len(value) > limit or (pattern and not re.fullmatch(pattern, value)) or (choices and value not in choices):
        invalid(f"{name} 格式不正确。")
    return value


def integer(raw, name, low=1, high=2**63 - 1):
    if isinstance(raw, str) and re.fullmatch(r"[0-9]{1,19}", raw):
        raw = int(raw)
    if type(raw) is not int or not low <= raw <= high:
        invalid(f"{name} 必须是 {low}–{high} 的整数。")
    return raw


def paging():
    return integer(request.args.get("page", 1), "page", high=100000), integer(
        request.args.get("page_size", 20), "page_size", high=100
    )


def body():
    value = request.get_json()
    if not isinstance(value, dict):
        invalid("请求体必须是 JSON 对象。")
    return value


def owner():
    user = session.get("user_id")
    if not user:
        raise Problem(401, "authentication_required", "请先登录维护者账号。")
    return user


def owned(conn, set_id, lock=False):
    row = conn.execute("SELECT * FROM gene_set WHERE id = %s" + (" FOR UPDATE" if lock else ""),
                       (integer(set_id, "set_id"),)).fetchone()
    if row is None:
        not_found("找不到该集合。")
    if row["owner_id"] != owner():
        raise Problem(403, "forbidden", "该集合属于另一维护者。")
    return row


def existing_protein(conn, accession):
    accession = accession.upper()
    if not re.fullmatch(ACCESSION, accession):
        invalid("accession 格式不正确。")
    if conn.execute("SELECT 1 FROM current_protein WHERE accession=%s", (accession,)).fetchone() is None:
        not_found("当前快照没有这个蛋白质。")
    return accession


class Health(Resource):
    def get(self):
        db().execute("SELECT 1")
        return {"status": "ok"}


class Summary(Resource):
    def get(self):
        return read.batch_summary(db())


class Genes(Resource):
    def get(self):
        filters = {
            "q": parameter("q", transform=str.lower),
            "species": parameter("species", pattern=r"[1-9]\d{0,8}"),
            "go": parameter("go", 10, GO, transform=str.upper),
        }
        return read.genes(db(), {key: value for key, value in filters.items() if value is not None}, *paging())


class Proteins(Resource):
    def get(self):
        value = parameter("go_all", 21, rf"{GO}(?:,{GO})?", transform=str.upper, required=True)
        return read.proteins(db(), value.split(","), *paging())


class Protein(Resource):
    def get(self, accession):
        conn = db()
        return read.detail(conn, existing_protein(conn, accession))


class Annotations(Resource):
    def get(self, accession):
        conn = db()
        accession = existing_protein(conn, accession)
        filters = {
            "aspect": parameter("aspect", choices=ASPECTS, transform=str.upper),
            "evidence": parameter("evidence", 4, "[A-Z]{2,4}", transform=str.upper),
            "go": parameter("go", 10, GO, transform=str.upper),
            "reference": parameter("reference", 100),
            "polarity": parameter("polarity", choices=("all", "positive", "negative"), default="all"),
        }
        return read.annotations(conn, accession, {key: val for key, val in filters.items() if val is not None}, *paging())


class Visualization(Resource):
    def get(self, accession):
        conn = db()
        return atlas.visualization(conn, existing_protein(conn, accession))


class Structure(Resource):
    def get(self, accession):
        conn = db()
        model = atlas.protein_model(conn, existing_protein(conn, accession))
        if model is None:
            not_found("此蛋白质没有随快照交付的 AlphaFold 模型。")
        path = current_app.config["VISUAL_DATA_DIRECTORY"] / "structures" / model["file_name"]
        if not path.is_file():
            not_found("本地结构文件不可用。")
        response = send_file(path, mimetype="chemical/x-pdb", conditional=False)
        response.headers["Content-Encoding"] = "gzip"
        return response


class Statistics(Resource):
    def get(self):
        group = parameter("group", choices=("aspect", "evidence"), default="aspect")
        filters = {
            "include_negative": parameter("include_negative", choices=("true", "false"), default="false") == "true",
            "accession": parameter("accession", pattern=ACCESSION, transform=str.upper),
            "aspect": parameter("aspect", choices=ASPECTS, transform=str.upper),
        }
        return {"group": group, "filters": filters, "items": read.statistics(db(), group, filters)}


class Session(Resource):
    def get(self):
        username = session.get("username")
        return {"username": username}

    def post(self):
        data = body()
        username, password = data.get("username"), data.get("password")
        if not isinstance(username, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", username):
            invalid("用户名格式不正确。")
        if not isinstance(password, str) or not 1 <= len(password) <= 200:
            invalid("请输入密码。")
        user = db().execute("SELECT * FROM app_user WHERE username=%s", (username,)).fetchone()
        valid = check_password_hash(user["password_hash"] if user else MISSING_HASH, password)
        if not user or not valid:
            raise Problem(401, "invalid_credentials", "用户名或密码错误。")
        session.clear()
        session.update(user_id=user["id"], username=user["username"])
        return {"username": username}

    def delete(self):
        session.clear()
        return {"username": None}


def set_name(data):
    name = data.get("name")
    description = data.get("description")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        invalid("集合名称长度必须是 1–80 个字符。")
    if description is not None and (not isinstance(description, str) or len(description.strip()) > 500):
        invalid("集合说明最多 500 个字符。")
    return name.strip(), (description.strip() or None) if description is not None else None


class GeneSets(Resource):
    def get(self):
        user = owner()
        return sets.list_sets(db(), user, *paging())

    def post(self):
        user = owner()
        name, description = set_name(body())
        row = db().execute("""INSERT INTO gene_set(owner_id,name,description) VALUES (%s,%s,%s)
            ON CONFLICT (owner_id,name) DO NOTHING RETURNING id,name,description,created_at""",
            (user, name, description)).fetchone()
        if row is None:
            raise Problem(409, "duplicate_set", "已有同名集合。")
        return row, 201


class GeneSet(Resource):
    def get(self, set_id):
        owner()
        row = owned(db(), set_id)
        return {key: row[key] for key in ("id", "name", "description", "created_at")}

    def patch(self, set_id):
        owner()
        conn = db()
        row = owned(conn, set_id, lock=True)
        name, description = set_name(body())
        result = conn.execute("""UPDATE gene_set SET name=%s, description=%s WHERE id=%s
            RETURNING id,name,description,created_at""", (name, description, row["id"])).fetchone()
        return result

    def delete(self, set_id):
        owner()
        conn = db()
        owned(conn, set_id, lock=True)
        conn.execute("DELETE FROM gene_set WHERE id=%s", (set_id,))
        return {"deleted": True}


class Members(Resource):
    def get(self, set_id):
        owner()
        conn = db()
        owned(conn, set_id)
        return sets.list_members(conn, set_id, *paging())

    def post(self, set_id):
        owner()
        raw = body().get("gene_ids")
        if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
            invalid("gene_ids 必须包含 1–100 个编号。")
        ids = sorted({integer(item, "gene_ids") for item in raw})
        conn = db()
        owned(conn, set_id, lock=True)
        known = conn.execute("""SELECT DISTINCT gene_id FROM current_gene_protein WHERE gene_id = ANY(%s::bigint[])""",
                             (ids,)).fetchall()
        missing = sorted(set(ids) - {row["gene_id"] for row in known})
        if missing:
            raise Problem(422, "unknown_gene", f"当前快照没有这些基因编号：{', '.join(map(str, missing))}。本次未加入成员。")
        inserted = conn.execute("""INSERT INTO gene_set_member(set_id,gene_id)
            SELECT %s, unnest(%s::bigint[]) ON CONFLICT DO NOTHING RETURNING gene_id""",
            (set_id, ids)).fetchall()
        return {"added": len(inserted), "already_present": len(ids) - len(inserted), "unique_requested": len(ids)}


class Member(Resource):
    def delete(self, set_id, gene_id):
        owner()
        conn = db()
        owned(conn, set_id, lock=True)
        gene_id = integer(gene_id, "gene_id")
        row = conn.execute("DELETE FROM gene_set_member WHERE set_id=%s AND gene_id=%s RETURNING gene_id",
                           (set_id, gene_id)).fetchone()
        if row is None:
            not_found("找不到该成员。")
        return {"deleted": True}


class Comparison(Resource):
    def get(self, set_id):
        owner()
        other = integer(request.args.get("other"), "other")
        op = parameter("op", choices=sets.OPERATIONS, default="intersection")
        fmt = parameter("format", choices=("json", "csv"), default="json")
        conn = db()
        owned(conn, set_id)
        owned(conn, other)
        if fmt == "json":
            return sets.compare(conn, set_id, other, op, *paging())
        rows = sets.compare(conn, set_id, other, op, 1, 1, export=True)
        if len(rows) > 10000:
            raise Problem(422, "export_limit", "CSV 导出上限为 10000 行。")
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(("gene_id", "symbol", "namespace", "source_id", "accessions"))
        for row in rows:
            values = [str(row["id"]), row["symbol"], row["namespace"], row["source_id"], "|".join(row["accessions"])]
            writer.writerow(["'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else value for value in values])
        return Response("\ufeff" + output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="gene-set-comparison.csv"'})


class Batches(Resource):
    def get(self):
        return read.page(db(), """SELECT b.*, s.version AS uniprot_version,
            (SELECT count(*) FROM import_rejection r WHERE r.batch_id=b.id AND r.entity_type='mapping') AS rejected_mappings
            FROM import_batch b JOIN import_source s ON s.batch_id=b.id AND s.name='uniprot'""", {}, "id DESC", *paging())


class Batch(Resource):
    def get(self, batch_id):
        batch_id = integer(batch_id, "batch_id")
        conn = db()
        row = conn.execute("SELECT * FROM import_batch WHERE id=%s", (batch_id,)).fetchone()
        if row is None:
            not_found("找不到该导入批次。")
        row["sources"] = conn.execute("SELECT * FROM import_source WHERE batch_id=%s ORDER BY name", (batch_id,)).fetchall()
        row["rejection_count"] = conn.execute("SELECT count(*) AS total FROM import_rejection WHERE batch_id=%s", (batch_id,)).fetchone()["total"]
        return row


class Rejections(Resource):
    def get(self, batch_id):
        batch_id = integer(batch_id, "batch_id")
        conn = db()
        if conn.execute("SELECT 1 FROM import_batch WHERE id=%s", (batch_id,)).fetchone() is None:
            not_found("找不到该导入批次。")
        entity = parameter("entity_type", choices=("mapping", "annotation"))
        return read.page(conn, """SELECT id,entity_type,source_id,reason FROM import_rejection WHERE batch_id=%(batch)s
            AND (%(entity)s::text IS NULL OR entity_type=%(entity)s)""", {"batch": batch_id, "entity": entity}, "id", *paging())


class Terms(Resource):
    def get(self):
        q = parameter("q", transform=str.lower)
        aspect = parameter("aspect", choices=ASPECTS, transform=str.upper)
        return read.page(db(), """SELECT g.go_id, g.label, g.aspect, g.is_obsolete
            FROM go_term g WHERE g.batch_id=(SELECT max(id) FROM import_batch)
            AND (%(q)s::text IS NULL OR lower(go_id)=%(q)s OR strpos(lower(label),%(q)s)>0)
            AND (%(aspect)s::text IS NULL OR aspect=%(aspect)s)""", {"q": q, "aspect": aspect}, "go_id", *paging())


def create_app(config=None):
    app = Flask(__name__)
    app.json = ISOJSON(app)
    app.config.update(
        DATABASE_URL=os.getenv("DATABASE_URL"), SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
        VISUAL_DATA_DIRECTORY=Path(os.getenv("VISUAL_DATA_DIRECTORY") or
                                   Path(__file__).resolve().parents[2] / "data" / "visual"),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1", MAX_CONTENT_LENGTH=32 * 1024,
    )
    app.config.update(config or {})
    if not app.config["DATABASE_URL"] or not app.config["SECRET_KEY"]:
        raise RuntimeError("DATABASE_URL and FLASK_SECRET_KEY must be configured")

    @app.before_request
    def prepare():
        g.database_url = app.config["DATABASE_URL"]
        if request.method in ("POST", "PATCH", "DELETE") and request.headers.get("X-Requested-With") != "KinaseAtlas":
            raise Problem(403, "request_header_required", "缺少写请求所需的同源标记。")

    @app.after_request
    def finish(response):
        if "conn" in g:
            if response.status_code < 400:
                g.conn.commit()
            else:
                g.conn.rollback()
        if request.path.startswith(PREFIX):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.teardown_request
    def close(_error):
        if "conn" in g:
            g.conn.close()

    @app.errorhandler(Problem)
    def problem(exc):
        return error(exc.status, exc.code, exc.message)

    @app.errorhandler(psycopg.errors.UniqueViolation)
    def unique(_error):
        return error(409, "duplicate_set", "已有同名集合。")

    @app.errorhandler(404)
    def missing(_error):
        return error(404, "not_found", "找不到请求的 API 路径。")

    @app.errorhandler(500)
    def internal(_error):
        return error(500, "internal_error", "服务器暂时无法完成请求。")

    api = JsonApi(app)
    api.representations["application/json"] = lambda data, status, headers=None: app.response_class(
        app.json.dumps(data) + "\n", status=status, headers=headers, mimetype="application/json"
    )
    for resource, path in [
        (Health, "/health"), (Summary, "/summary"), (Genes, "/genes"), (Terms, "/go-terms"),
        (Proteins, "/proteins"), (Protein, "/proteins/<accession>"),
        (Annotations, "/proteins/<accession>/annotations"),
        (Visualization, "/proteins/<accession>/visualization"), (Structure, "/proteins/<accession>/structure"),
        (Statistics, "/statistics"),
        (Session, "/auth/session"), (GeneSets, "/gene-sets"), (GeneSet, "/gene-sets/<int:set_id>"),
        (Members, "/gene-sets/<int:set_id>/members"), (Member, "/gene-sets/<int:set_id>/members/<int:gene_id>"),
        (Comparison, "/gene-sets/<int:set_id>/comparison"), (Batches, "/import-batches"),
        (Batch, "/import-batches/<int:batch_id>"), (Rejections, "/import-batches/<int:batch_id>/rejections"),
    ]:
        api.add_resource(resource, PREFIX + path)
    return app
