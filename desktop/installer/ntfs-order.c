/*
 * Loaded into ntfsresize while the installer makes a Windows partition smaller.
 *
 * ntfsresize moves the data of a file first and then changes the file's record, but it leaves it to the
 * disk what is written first. When the power goes in between, a record can point to data that never
 * arrived, and the file is lost. So wait for the data before each record. The old copy stays where it
 * was until the end, so every file is whole at any moment. tests/ntfs_power_test.py tries it.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>

ssize_t pwrite(int file, const void *data, size_t size, off_t place)
{
	static ssize_t (*next)(int, const void *, size_t, off_t);

	if (!next)
		next = (ssize_t (*)(int, const void *, size_t, off_t))dlsym(RTLD_NEXT, "pwrite");
	/* A record of a file or of a folder's list, or the start of the partition, which holds its size. */
	if (place == 0 || (size >= 4 && (!memcmp(data, "FILE", 4) || !memcmp(data, "INDX", 4))))
		if (fdatasync(file) && errno != EINVAL)
			return -1;
	return next(file, data, size, place);
}

/* The same function on a 64-bit computer. Which name a program asks for depends on how it was built. */
_Static_assert(sizeof(off_t) == 8, "64-bit places");
ssize_t pwrite64(int file, const void *data, size_t size, off_t place) __attribute__((alias("pwrite")));
