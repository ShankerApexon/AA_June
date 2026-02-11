import psycopg2

conn = psycopg2.connect(
    host="localhost",
    database="postgres",
    user="postgres",
    password="1234",
    port = 5432
)

cur = conn.cursor()

# cur.execute("""CREATE TABLE IF NOT EXISTS test_table (
#             id INT PRIMARY KEY,
#             name VARCHAR(50),
#             age INT,
#             gender CHAR(1)
#             )
#             """)

# cur.execute("""INSERT INTO test_table (id, name, age, gender) VALUES
#             (1, 'Alice', 30, 'F'),
#             (2, 'Bob', 25, 'M'),
#             (3, 'Charlie', 35, 'M')
#             ON CONFLICT (id) DO NOTHING
#             """)

cur.execute("""SELECT * FROM test_table""")
print(cur.fetchall())

conn.commit()
cur.close()
conn.close()