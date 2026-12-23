/* What the file manager and valcon-picture say to each other, over a socket pair. */
#pragma once
#include <cstdint>

constexpr int PICTURE_LARGEST = 2048;

/** Comes with the file. */
struct PictureWish {
	std::uint32_t number, size;	// the picture has to fit in a square of this size
	std::uint32_t page;	// of a document, from 0
	std::uint32_t film;	// 1 for a film or a song
};

/** Comes with the picture, four bytes for each point. Without one, there is no picture of that file. */
struct PictureReply {
	std::uint32_t number;
	std::int32_t width, height;	// of the picture
	std::int32_t fullWidth, fullHeight;	// of what is in the file, or 0 if that has no size in points
	std::int32_t pages;	// of a document, or 0
};
