from .read import GENE_COLUMNS, page

OPERATIONS = {"intersection": "INTERSECT", "union": "UNION", "a_minus_b": "EXCEPT", "b_minus_a": "EXCEPT"}


def list_sets(conn, user, number, size):
    return page(conn, """SELECT s.id, s.name, s.description, s.created_at, count(m.gene_id) AS member_count
        FROM gene_set s LEFT JOIN gene_set_member m ON m.set_id = s.id
        WHERE s.owner_id = %(user)s GROUP BY s.id""", {"user": user}, "created_at DESC, id DESC", number, size)


def list_members(conn, set_id, number, size):
    return page(conn, f"""SELECT {GENE_COLUMNS}, m.added_at
        FROM gene_set_member m JOIN gene g ON g.id = m.gene_id WHERE m.set_id = %(set_id)s""",
                {"set_id": set_id}, "symbol, id", number, size)


def compare(conn, a, b, op, number, size, export=False):
    if op == "b_minus_a":
        a, b = b, a
    query = f"""WITH compared AS (
        SELECT gene_id FROM gene_set_member WHERE set_id = %(a)s
        {OPERATIONS[op]}
        SELECT gene_id FROM gene_set_member WHERE set_id = %(b)s
    )
    SELECT {GENE_COLUMNS} FROM compared c JOIN gene g ON g.id = c.gene_id"""
    params = {"a": a, "b": b}
    if export:
        return conn.execute(query + " ORDER BY symbol, id LIMIT 10001", params).fetchall()
    return page(conn, query, params, "symbol, id", number, size)
