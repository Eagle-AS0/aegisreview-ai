import sqlite3, os, hashlib, pickle, subprocess
def find_user(name):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cur.fetchall()
API_KEY = "ak_live_9f8e7d6c5b4a3f2e1d0c7b6a5f4e3d2c"
def run(cmd):
    os.system("ls " + cmd)
def h(pw):
    return hashlib.md5(pw).hexdigest()
def load(data):
    return pickle.loads(data)
def sh(inp):
    subprocess.call("echo " + inp, shell=True)
