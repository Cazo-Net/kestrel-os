"""Runs behind the seal, where a game has to find the graphics card too. Ends with 0 if Proton's way to 3D works on one."""
import ctypes
import struct
import sys

# What DXVK 3 needs besides Vulkan 1.3, by https://github.com/doitsujin/dxvk/wiki/Driver-support. Drivers with Vulkan 1.4 have it, and so has the one for
# AMD's older cards, which still says 1.3.
OLDEST = 1 << 22 | 3 << 12
EXTENSIONS = (b"VK_EXT_depth_clip_enable", b"VK_EXT_robustness2", b"VK_EXT_transform_feedback", b"VK_KHR_load_store_op_none", b"VK_KHR_maintenance5",
              b"VK_KHR_maintenance6")
INT64, INT16, FEATURES = 40, 41, 55   # places in VkPhysicalDeviceFeatures, and how many there are
PROCESSOR = 4   # the kind of "card" that is only a program. Wine's own way to 3D is faster then
NUMBER, PLACE = ctypes.c_uint32, ctypes.c_void_p


def words(*fields):
    """A structure as C lays it out: numbers of 32 bits, and addresses of what is kept here meanwhile."""
    kind = type("Words", (ctypes.Structure,), {"_fields_": [(f"field{n}", NUMBER if isinstance(value, int) else PLACE) for n, value in enumerate(fields)]})
    made = kind(*(value if isinstance(value, int) or value is None else ctypes.cast(ctypes.pointer(value), PLACE) for value in fields))
    made.kept = fields
    return made


def works():
    """True if a card can be opened with all that DXVK asks for."""
    vulkan, instance, count = ctypes.CDLL("libvulkan.so.1"), PLACE(), NUMBER()
    if vulkan.vkCreateInstance(ctypes.byref(words(1, None, 0, words(0, None, None, 0, None, 0, OLDEST), 0, None, 0, None)), None, ctypes.byref(instance)):
        return False
    vulkan.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), None)
    cards = (PLACE * count.value)()
    vulkan.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), cards)
    names, features = (ctypes.c_char_p * len(EXTENSIONS))(*EXTENSIONS), (NUMBER * FEATURES)()
    features[INT64] = features[INT16] = 1
    queue = words(2, None, 0, 0, 1, ctypes.c_float(1))
    wanted = words(3, None, 0, 1, queue, 0, None, len(names), names, features)
    for card in cards:
        about = ctypes.create_string_buffer(4096)
        vulkan.vkGetPhysicalDeviceProperties(PLACE(card), about)
        version, _driver, _maker, _model, kind = struct.unpack_from("<5I", about)
        if version >= OLDEST and kind != PROCESSOR and not vulkan.vkCreateDevice(PLACE(card), ctypes.byref(wanted), None, ctypes.byref(PLACE())):
            return True
    return False


if __name__ == "__main__":
    sys.exit(not works())
