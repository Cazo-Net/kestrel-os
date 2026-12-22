"""The pages of Valcon Settings, in the order of the list."""
from pages.overview import Overview
from pages.network import Network
from pages.bluetooth import Bluetooth
from pages.sound import Sound
from pages.display import Display
from pages.power import Power
from pages.energy import Energy
from pages.appearance import Appearance
from pages.keyboard import Keyboard
from pages.pointer import Pointer
from pages.notifications import Notifications
from pages.apps import Apps
from pages.accessibility import Accessibility
from pages.region import Region
from pages.users import Users
from pages.printers import Printers
from pages.storage import Storage
from pages.security import Security
from pages.updates import Updates
from pages.about import About

PAGES = (Overview, Appearance, Display, Network, Bluetooth, Sound, Notifications, Power, Energy, Security, Updates, Apps,
         Keyboard, Pointer, Accessibility, Region, Users, Printers, Storage, About)
