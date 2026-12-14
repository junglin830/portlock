import os, socket, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
PL = os.path.join(HERE, "..", "portlock.py")

def run(env, *a):
    return subprocess.run([sys.executable, PL] + list(a), capture_output=True, text=True, env=env).stdout.strip()

def main():
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, PORTLOCK_FILE=os.path.join(d, "reg.json"))
        a1 = run(env, "claim", "--name", "a", "--cat", "dev")
        a2 = run(env, "claim", "--name", "a", "--cat", "dev")
        b = run(env, "claim", "--name", "b", "--cat", "dev")
        assert a1 == a2, (a1, a2)                 # same name -> same port
        assert a1 != b, (a1, b)                   # different names never share
        # a port someone is listening on is never handed out
        s = socket.socket(); s.bind(("127.0.0.1", int(b) + 1)); s.listen(1)
        c = run(env, "claim", "--name", "c", "--cat", "dev")
        assert int(c) != int(b) + 1, c
        s.close()
        assert run(env, "release", "--name", "a") == "released 1"
        print("portlock OK")

if __name__ == "__main__":
    main()