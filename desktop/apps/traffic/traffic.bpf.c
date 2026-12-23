/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Runs in the kernel and counts the bytes of every network socket, for Valcon Monitor.
 * It only looks: both programs always return 1, which lets the packet or the socket through.
 */
#include <linux/bpf.h>
#include <linux/if_ether.h>
#include <linux/in.h>
#include <linux/ip.h>
#include <linux/ipv6.h>
#include <bpf/bpf_endian.h>
#include <bpf/bpf_helpers.h>
#include "traffic.h"

#define PASS 1
#define LOOPBACK 1

char LICENSE[] SEC("license") = "GPL";

const volatile int may_ask_name = 1;	/* the loader sets this to 0 where the kernel refuses */

/* The loader empties this every second, so it holds only what is moving now. */
struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(max_entries, 16384);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__type(key, struct flow);
	__type(value, struct count);
} flows SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_LRU_HASH);
	__uint(max_entries, 16384);
	__type(key, __u64);
	__type(value, struct owner);
} owners SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 1024 * 1024);
} names SEC(".maps");

/* The sockets that were made just now. */
struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 256 * 1024);
} births SEC(".maps");

/* Bytes that found no room in flows. */
struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__uint(max_entries, 1);
	__type(key, __u32);
	__type(value, __u64);
} missed SEC(".maps");

/* Pass on what follows the first bytes of a packet, of which there must be more than at. */
static __always_inline void copy(struct __sk_buff *skb, struct flow *f, __u32 what, __u32 at)
{
	__u32 size = skb->len - at;
	struct said *s;

	if (size > SAID)
		size = SAID;
	barrier_var(size);
	/* This changes nothing. It shows the kernel that the size is 1 to SAID even where the processor
	 * guesses the way of a comparison wrong: before Linux 6.17 it loads nothing else. */
	size = ((size - 1) & (SAID - 1)) + 1;
	s = bpf_ringbuf_reserve(&names, sizeof(*s), 0);
	if (!s)
		return;
	s->cookie = f->cookie;
	__builtin_memcpy(s->remote, f->remote, sizeof(s->remote));
	s->what = what;
	s->size = size;
	if (bpf_skb_load_bytes(skb, at, s->data, size))
		bpf_ringbuf_discard(s, 0);
	else
		bpf_ringbuf_submit(s, 0);
}

static __always_inline int look(struct __sk_buff *skb, int way)
{
	__u32 at, segments = skb->gso_segs, bytes = skb->len, zero = 0;
	struct flow f = {};
	struct count *c;
	__u8 head[14] = {};	/* TCP up to its flags, or UDP */

	if (skb->ifindex == LOOPBACK)
		return PASS;
	if (skb->protocol == bpf_htons(ETH_P_IP)) {
		struct iphdr ip;

		if (bpf_skb_load_bytes(skb, 0, &ip, sizeof(ip)))
			return PASS;
		f.remote[10] = f.remote[11] = 0xff;
		__builtin_memcpy(f.remote + 12, way == SENT ? &ip.daddr : &ip.saddr, 4);
		f.protocol = ip.protocol;
		at = ip.ihl * 4;
	} else if (skb->protocol == bpf_htons(ETH_P_IPV6)) {
		struct ipv6hdr ip;

		if (bpf_skb_load_bytes(skb, 0, &ip, sizeof(ip)))
			return PASS;
		__builtin_memcpy(f.remote, way == SENT ? &ip.daddr : &ip.saddr, 16);
		f.protocol = ip.nexthdr;	/* an extension header is rare, and shows as itself */
		at = sizeof(ip);
	} else {
		return PASS;
	}
	f.cookie = bpf_get_socket_cookie(skb);
	f.cgroup = bpf_skb_cgroup_id(skb);
	f.card = skb->ifindex;
	if (f.protocol == IPPROTO_TCP || f.protocol == IPPROTO_UDP) {
		__u16 first, second;

		if (bpf_skb_load_bytes(skb, at, head, f.protocol == IPPROTO_TCP ? 14 : 8))
			return PASS;
		first = head[0] << 8 | head[1];
		second = head[2] << 8 | head[3];
		f.remote_port = way == SENT ? second : first;
		f.local_port = way == SENT ? first : second;
		at += f.protocol == IPPROTO_TCP ? (head[12] >> 4) * 4 : 8;
	}
	if (segments > 1)	/* several packets that the kernel handles as one, with one header */
		bytes += (segments - 1) * at;
	else
		segments = 1;

	c = bpf_map_lookup_elem(&flows, &f);
	if (!c) {
		struct owner *o = bpf_map_lookup_elem(&owners, &f.cookie);
		struct count new = {};

		if (o) {
			new.pid = o->pid;
			__builtin_memcpy(new.name, o->name, sizeof(new.name));
		}
		bpf_map_update_elem(&flows, &f, &new, BPF_NOEXIST);
		c = bpf_map_lookup_elem(&flows, &f);
	}
	if (c) {
		__sync_fetch_and_add(&c->bytes[way], bytes);
		__sync_fetch_and_add(&c->packets[way], segments);
	} else {
		__u64 *m = bpf_map_lookup_elem(&missed, &zero);

		if (m)
			__sync_fetch_and_add(m, bytes);
	}

	if (way == RECEIVED && f.protocol == IPPROTO_UDP && f.remote_port == 53 && skb->len > at) {
		copy(skb, &f, DNS, at);
	} else if (way == SENT && f.protocol == IPPROTO_TCP && skb->len > at + 6) {
		__u8 start[6];

		if (!bpf_skb_load_bytes(skb, at, start, sizeof(start)) && start[0] == 22 && start[1] == 3 && start[5] == 1)
			copy(skb, &f, TLS, at);
	}
	return PASS;
}

SEC("cgroup_skb/ingress")
int received(struct __sk_buff *skb)
{
	return look(skb, RECEIVED);
}

SEC("cgroup_skb/egress")
int sent(struct __sk_buff *skb)
{
	return look(skb, SENT);
}

/* Who makes a socket. Later, packets come and go without a process. */
SEC("cgroup/sock_create")
int made(struct bpf_sock *sk)
{
	struct owner o = {.pid = bpf_get_current_pid_tgid() >> 32};
	__u64 cookie = bpf_get_socket_cookie(sk);
	struct made m = {};

	if (may_ask_name)
		bpf_get_current_comm(o.name, sizeof(o.name));
	bpf_map_update_elem(&owners, &cookie, &o, BPF_ANY);
	m.cookie = cookie;
	m.pid = o.pid;
	bpf_ringbuf_output(&births, &m, sizeof(m), 0);
	return PASS;
}
