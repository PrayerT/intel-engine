# match_test.py
import match, sqlite3, json
def _seed(db):
    c = sqlite3.connect(db)
    c.execute("""CREATE TABLE subs(sub_id TEXT PRIMARY KEY, channel TEXT, user_addr TEXT,
        regions TEXT, prod_emb TEXT)""")
    c.execute("CREATE TABLE sub_items(sub_id TEXT, item_id TEXT, ts REAL, PRIMARY KEY(sub_id,item_id))")
    # LED 订阅: 产品锚点 [1,0]; 鞋类订阅: 锚点 [0,1]; 都在墨西哥
    c.execute("INSERT INTO subs VALUES('led','email','led@x','[\"墨西哥\"]','[[1.0,0.0]]')")
    c.execute("INSERT INTO subs VALUES('shoe','email','shoe@x','[\"墨西哥\"]','[[0.0,1.0]]')")
    c.commit(); c.close()

def test_match_routes_by_product(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db"); _seed(db)
    monkeypatch.setattr(match, "SUBS", db)
    raw = {"region": "墨西哥", "scope": "vertical", "source_url": "http://x/led1", "title_zh": "LED进口"}
    n = match.match_item_to_subs(raw, [1.0, 0.0])      # 像 LED 的条目
    assert n == 1
    c = sqlite3.connect(db)
    hit = [r[0] for r in c.execute("SELECT sub_id FROM sub_items").fetchall()]; c.close()
    assert hit == ["led"]                               # 只进 LED 订阅, 不进鞋类

def test_active_sub_queries_union(tmp_path, monkeypatch):
    db = str(tmp_path / "subs.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE subs(sub_id TEXT, channel TEXT, user_addr TEXT, queries TEXT)")
    c.execute("INSERT INTO subs VALUES('a','email','a@x','[\"arancel LED\",\"NOM\"]')")
    c.execute("INSERT INTO subs VALUES('b','email','b@x','[\"NOM\",\"DOF reforma\"]')")
    c.commit(); c.close()
    import match; monkeypatch.setattr(match, "SUBS", db)
    qs = match.active_sub_queries()
    assert qs == ["arancel LED", "NOM", "DOF reforma"]
