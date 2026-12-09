# SPDX-License-Identifier: GPL-3.0-or-later
"""tcpq.py -- a process's TCP send backlog, read from /proc (Linux).

The feed's ffmpeg sends the RTMP stream through a tee output with a
fifo (RTMPFeed13), so a network leg slower than the stream backs up
inside ffmpeg without any back-pressure the host's pipe writes could
see.  The kernel's send queue on ffmpeg's RTMP socket is the visible
end of that backlog: bytes written but not yet acknowledged by the far
end (in flight plus not yet sent).  A queue near the socket's send
buffer ceiling means the fifo behind it is filling too (2026-12-09,
after run 20261208-203204).
"""
import os

ESTABLISHED = "01"      #< /proc/net/tcp's st for TCP_ESTABLISHED


def socket_inodes(pid, proc="/proc"):
    """-> the inode numbers (as strings) of pid's open sockets, or None
    if its fds cannot be read (gone, or not ours)."""
    fddir = f"{proc}/{pid}/fd"
    try:
        names = os.listdir(fddir)
    except OSError:
        return None
    inodes = set()
    for n in names:
        try:
            link = os.readlink(f"{fddir}/{n}")
        except OSError:
            continue                    # closed meanwhile
        if link.startswith("socket:[") and link.endswith("]"):
            inodes.add(link[8:-1])
    return inodes


def parse_tcp_table(text, inodes):
    """-> (sockets, bytes): the ESTABLISHED rows of a /proc/net/tcp(6)
    table whose inode is in `inodes`, and the sum of their tx_queue."""
    n = q = 0
    for line in text.splitlines()[1:]:
        p = line.split()
        # sl local rem st tx_queue:rx_queue tr:tm retrnsmt uid timeout inode
        if len(p) < 10 or p[3] != ESTABLISHED or p[9] not in inodes:
            continue
        n += 1
        q += int(p[4].split(":")[0], 16)
    return n, q


def tcp_sendq(pid, proc="/proc"):
    """-> (sockets, bytes): pid's established TCP sockets and the sum of
    their send queues; None if pid's fds cannot be read."""
    inodes = socket_inodes(pid, proc)
    if inodes is None:
        return None
    n = q = 0
    if inodes:
        for table in ("tcp", "tcp6"):
            try:
                with open(f"{proc}/{pid}/net/{table}") as f:
                    text = f.read()
            except OSError:
                continue
            a, b = parse_tcp_table(text, inodes)
            n += a
            q += b
    return n, q
