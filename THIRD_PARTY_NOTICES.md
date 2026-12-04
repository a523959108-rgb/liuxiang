# Third-party notices

The **Liuxiang application source** is licensed under MIT. The self-contained
macOS distribution also carries software under its own licenses:

- **CPython**: Python Software Foundation License and the notices reproduced in
  the Python license. The complete runtime license is copied into the app.
- **PyInstaller bootloader**: GPL with the PyInstaller bootloader exception,
  allowing applications to be distributed under their own licenses. The full
  PyInstaller license and exception are included in the app.
- **tzdata**: Apache License 2.0 for the Python package; the underlying IANA time
  zone database has its own public-domain notices, retained with the package.
- **OpenSSL**, when linked by the Python distribution: Apache License 2.0.
- **liblzma / XZ Utils**, when linked by the Python distribution: applicable
  upstream notices, including the 0BSD library license, are included.
- **SQLite**: public domain.
- Additional statically linked CPython dependencies, including bzip2, Expat,
  libffi, mpdecimal and zstd, retain their upstream notices in
  `licenses/python-runtime/`, also copied into the application bundle.

See `流向.app/Contents/Resources/Licenses/` for bundled license texts and
`Contents/Resources/backend/_internal/` for the actual runtime libraries.
System frameworks (AppKit, WebKit, ServiceManagement) are provided by macOS and
are not redistributed by this project.

No Clash or Mihomo binary is bundled. Liuxiang reads an already running local
Mihomo controller. It does not include subscriptions, nodes, browsing history,
credentials, or any user's traffic database in the installer or source repo.
