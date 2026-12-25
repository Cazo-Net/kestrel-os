"""Blender runs this to let Cycles, its renderer, use the graphics card. valcon_graphics/blender.py starts it.

Blender renders on the processor until someone picks a card in its preferences.
"""
import sys

import bpy

cycles = bpy.context.preferences.addons["cycles"].preferences
report = "--report" in sys.argv
for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):  # the fastest way first
    cards = [device.name for device in cycles.get_devices_for_type(kind) if device.type == kind]
    if cards:
        break
else:
    print("Cycles finds no graphics card that it can use.")
    sys.exit(0 if report else 1)

if report:
    print(f"Cycles can use {', '.join(cards)} ({kind}). It is set to {cycles.compute_device_type}.")
elif cycles.compute_device_type == "NONE":
    cycles.compute_device_type = kind
    bpy.ops.wm.save_userpref()
    # The setting above only offers the card. Each file says if it uses it, so change the file
    # that new ones start from.
    for scene in bpy.data.scenes:
        scene.cycles.device = "GPU"
        scene.cycles.denoising_use_gpu = True
    bpy.ops.wm.save_homefile()
