/* The startup's pictures: read one from a file, and lay one over another. */
#include <png.h>
#include <stdint.h>
#include <stdlib.h>

/* A picture with a palette: one byte for each pixel, and the colors of these. */
struct picture { int x, y, width, height; uint8_t *pixels; uint32_t colors[256]; };

static int load(struct picture *picture, const char *path)
{
	png_image png = {.version = PNG_IMAGE_VERSION};

	picture->pixels = NULL;
	if (!png_image_begin_read_from_file(&png, path))
		return 0;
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
