/* The startup's pictures: read one from a file or from its pieces, and lay one over another. */
#include <png.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#define PIECES "/usr/share/valcon/startup"

/* A picture with a palette: one byte for each pixel, and the colors of these. */
struct picture { int x, y, width, height; uint8_t *pixels; uint32_t colors[256]; };

/* Read the rest of a picture after its beginning has been read. */
static int finish(struct picture *picture, png_image png)
{
	png.format = PNG_FORMAT_BGRA_COLORMAP;
	picture->width = png.width;
	picture->height = png.height;
	picture->pixels = malloc(PNG_IMAGE_SIZE(png));
	if (picture->pixels && png_image_finish_read(&png, NULL, picture->pixels, 0, picture->colors))
		return 1;
	png_image_free(&png);
	free(picture->pixels);
	picture->pixels = NULL;
	return 0;
}

static int load(struct picture *picture, const char *path)
{
	png_image png = {.version = PNG_IMAGE_VERSION};

	picture->pixels = NULL;
	return png_image_begin_read_from_file(&png, path) && finish(picture, png);
}

/* Read a picture in the colors of a theme from the pieces that generate.py cut. valcon-startup-pictures
   puts all of them together at once, which takes a slow computer some seconds. */
static int load_pieces(struct picture *picture, const char *name, const char *theme)
{
	enum { ENTRY = 110, SPACE = 1 << 21 }; /* cpio's description of a file, before the file's name */
	static char *bytes;
	png_image png = {.version = PNG_IMAGE_VERSION};
	char path[3][300];
	size_t length = 0;
	unsigned name_length;

	picture->pixels = NULL;
	if (!bytes && !(bytes = malloc(SPACE)))
		return 0;
	/* Pictures called "solid" have a palette without transparency. */
	snprintf(path[0], sizeof *path, PIECES "/%s.solid.1", name);
	const char *solid = access(path[0], R_OK) ? "" : ".solid";
	snprintf(path[0], sizeof *path, PIECES "/%s%s.1", name, solid);
	snprintf(path[1], sizeof *path, PIECES "/%s%s.palette", theme, solid);
	snprintf(path[2], sizeof *path, PIECES "/%s%s.2", name, solid);
	if (access(path[1], R_OK))
		snprintf(path[1], sizeof *path, PIECES "/dark%s.palette", solid);
	for (int i = 0; i < 3; i++) {
		FILE *file = fopen(path[i], "r");
		if (!file)
			return 0;
		length += fread(bytes + length, 1, SPACE - length, file);
		fclose(file);
	}
	if (length <= ENTRY || length == SPACE || sscanf(bytes + ENTRY - 16, "%8x", &name_length) != 1)
		return 0;
	size_t begin = (ENTRY + (size_t)name_length + 3) & ~(size_t)3;
	return begin < length && png_image_begin_read_from_memory(&png, bytes + begin, length - begin) && finish(picture, png);
}

/* Lay a picture over what is in the memory of a display. Parts outside the display are left out. Solid
   pixels hold the scene behind them too, but not the name, so whatever is brighter stays. */
static void lay(const struct picture *picture, uint8_t *onto, int width, int height, size_t line_length)
{
	for (int row = 0; row < picture->height; row++) {
		int y = picture->y + row;
		if (y < 0 || y >= height)
			continue;
		uint8_t *line = onto + (size_t)y * line_length;
		for (int column = 0; column < picture->width; column++) {
			int x = picture->x + column;
			const uint8_t *from = (const uint8_t *)&picture->colors[picture->pixels[(size_t)row * picture->width + column]];
			if (x < 0 || x >= width || !from[3])
				continue;
			for (int c = 0; c < 3; c++)
				if (from[3] < 255)
					line[4 * x + c] = (from[c] * from[3] + line[4 * x + c] * (255 - from[3]) + 127) / 255;
				else if (from[c] > line[4 * x + c])
					line[4 * x + c] = from[c];
		}
	}
}
