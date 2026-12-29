# Builder for BamboUI + Dawn (+ the egui comparison app and the X11 meter).
# Based on the repo's sandbox image so the binaries match its libraries
# (Ubuntu 24.04 noble, LLVM 20); the measured steps then run in that sandbox
# image itself. Packages come from the signed Ubuntu archive (apt checks
# signatures and SHA256); Mesa's Vulkan driver is pinned to an exact version
# because its files are copied into the experiment cache for the runtime.
FROM digest-sandbox
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      cmake ninja-build git pkg-config clang-18 lld-18 \
      libx11-dev libx11-xcb-dev libxrandr-dev libxinerama-dev libxcursor-dev libxi-dev \
      libxext-dev libxkbcommon-dev libxdamage-dev libxfixes-dev libicu-dev libfreetype-dev libgl-dev \
      mesa-vulkan-drivers=25.2.8-0ubuntu0.24.04.5 mesa-libgallium=25.2.8-0ubuntu0.24.04.5 \
 && rm -rf /var/lib/apt/lists/*
USER pwuser
