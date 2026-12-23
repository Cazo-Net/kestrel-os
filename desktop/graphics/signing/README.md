# A graphics driver that is signed in advance

Today, Valcon builds NVIDIA's driver on each computer and signs it with a key made there. Games with a strict
anti-cheat refuse that, because anyone could sign anything with such a key. The tools here build NVIDIA's open kernel
modules once and sign them with one key of Valcon's own, which Epic can put on
[its list](https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2).

**Valcon doesn't use this yet.** There is no real key, and Epic hasn't been asked. With a test key, the package was
installed in QEMU on Linux 6.12, and Linux accepted the driver in the start for strict anti-cheats. No NVIDIA card was there. It is for cards from the GTX 16 and RTX 20 on.

## The key

```sh
./make-key /media/USB-STICK        # once, on the owner's own computer
```

- `valcon-drivers.key` is the secret part. Whoever has it and its password can sign code that runs with full rights on
  every computer that accepts the key. It stays with its owner, on a stick used for nothing else, with a copy in another
  safe place. It never goes to a server, into this repository, or into a message.
- `valcon-drivers.der` is the public part, for Epic and for everyone's computer.
- The key is marked for drivers only, so the boot loader doesn't accept it for Linux itself.
- If the secret part is lost, make a new key. If someone else may have it, tell Epic and every user at once, so that
  they stop accepting it.

## A new driver

For each new version of Linux or of the driver:

```sh
./build-driver out 6.12.122+deb13-amd64 7.3.4+deb13-amd64    # on any computer with Docker; about 5 minutes
./sign-driver out/unsigned.deb /media/USB-STICK              # on the owner's computer
```

NVIDIA's open modules are under the MIT licence and the GPL, so they may be passed on. The rest of the driver still comes from
NVIDIA's own package source. The package takes the place of `nvidia-kernel-open-dkms`, so no compiler is needed.

Each computer accepts the public part once, at the blue screen after a restart. A computer that has its own key there from the
earlier way has to remove that one, because Epic accepts no unknown key at all.
