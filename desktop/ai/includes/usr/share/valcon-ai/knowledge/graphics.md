# Graphics cards and drivers
Keywords: graphics card gpu driver nvidia geforce rtx gtx amd radeon intel arc blender secure mok nouveau vulkan camera webcam laptop
Open Graphics from the Start menu. It names the card and installs what fits. Don't download drivers from NVIDIA's or AMD's website.
- NVIDIA GTX 16, RTX 20 and newer: `sudo valcon-graphics install nvidia`.
- NVIDIA GTX 750 to GTX 1080 and TITAN V: `sudo valcon-graphics install nvidia-580`.
- Older NVIDIA cards, such as GTX 660, 770 or 780: only the free driver, too slow for most games.
- In VirtualBox or VMware, most Windows games don't start: that graphics card has no Vulkan.
- AMD and Intel: nothing to install, the drivers are built in.
- `valcon-graphics status` shows the cards and drivers, `sudo valcon-graphics remove nvidia` removes NVIDIA's.
- With Secure Boot on, NVIDIA's driver works only after you approve it: Graphics shows a code; restart; on the blue screen choose Enroll MOK, Continue, Yes, and type the code. Missed it? `sudo valcon-graphics approve` makes a new code, then restart.
- NVIDIA's driver runs with the newest Linux only, not with "Valcon OS with the older Linux".
- Blender: `valcon-graphics install blender`, without sudo.
- Built-in cameras behind Intel's image processor (IPU6, many business laptops): not in Valcon Camera. Firefox can use some of them. IPU7 has no support yet. Untested on a real laptop.
