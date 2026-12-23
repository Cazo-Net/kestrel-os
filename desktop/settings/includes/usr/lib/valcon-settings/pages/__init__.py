"""The pages of Valcon Settings, in the few groups of the list."""
from pages.overview import Overview
from pages.network import Network
from pages.bluetooth import Bluetooth
from pages.phone import Phone
from pages.sound import Sound
from pages.display import Display
from pages.power import Power
from pages.energy import Energy
from pages.everything import Everything
from pages.appearance import Appearance
from pages.keyboard import Keyboard
from pages.pointer import Pointer
from pages.notifications import Notifications
from pages.apps import Apps
from pages.accessibility import Accessibility
from pages.region import Region
from pages.users import Users
from pages.controllers import Controllers
from pages.printers import Printers
from pages.storage import Storage
from pages.security import Security
from pages.safety import Safety
from pages.permissions import Permissions
from pages.timeline import Timeline
from pages.updates import Updates
from pages.about import About
from pages.games import Games

# Each group is one entry in the list. Its pages are the tabs at the top.
GROUPS = (("Home", (Overview,)),
          ("Desktop and screen", (Appearance, Display)),
          ("Network", (Network, Bluetooth, Phone)),
          ("Sound", (Sound, Notifications)),
          ("Power", (Power, Energy)),
          ("Games", (Games,)),
          ("Security", (Safety, Security, Permissions, Updates, Timeline, Users)),
          ("Devices", (Keyboard, Pointer, Controllers, Printers, Storage)),
          ("System", (About, Apps, Region, Accessibility, Everything)))
