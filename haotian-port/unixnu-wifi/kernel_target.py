"""Target of the UniXNU Ath12kWifi component objects (stage 1 CI build).

Same defaults as UniXNU/UniXNU scripts/kernel_target.py: arm64-apple-ios17.0
unless UNIXNU_XNU_ARCH / UNIXNU_IOS_VERSION say otherwise. Only TRIPLE is
needed by UniXNU-sheng/scripts/build-ath12k-wifi.py; no Apple or vendor files.
"""
import os

ARCH = os.environ.get('UNIXNU_XNU_ARCH', 'arm64')
IOS_VERSION = os.environ.get('UNIXNU_IOS_VERSION', '17.0')
TRIPLE = f'{ARCH}-apple-ios{IOS_VERSION}'
