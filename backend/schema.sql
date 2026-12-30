CREATE TABLE IF NOT EXISTS products(
 sku TEXT PRIMARY KEY,name TEXT,brand TEXT,category TEXT,subcategory TEXT,material TEXT,color TEXT,size TEXT,weight REAL,cost REAL,price REAL,stock INTEGER,scene TEXT,audience TEXT,features TEXT,listed TEXT,status TEXT,note TEXT);
CREATE TABLE IF NOT EXISTS orders(
 order_id TEXT PRIMARY KEY,sku TEXT,day TEXT,qty INTEGER,price REAL,amount REAL,status TEXT);
CREATE TABLE IF NOT EXISTS competitors(
 brand TEXT,name TEXT,category TEXT,price REAL,promo REAL,sales INTEGER,reviews INTEGER,features TEXT,listed TEXT,activity TEXT,day TEXT,PRIMARY KEY(brand,name,day));
CREATE INDEX IF NOT EXISTS ix_orderday ON orders(day,sku);
CREATE INDEX IF NOT EXISTS ix_compday ON competitors(day);

CREATE TABLE IF NOT EXISTS imports(kind TEXT PRIMARY KEY, blocked INTEGER, warnings INTEGER, total INTEGER, updated TEXT);
