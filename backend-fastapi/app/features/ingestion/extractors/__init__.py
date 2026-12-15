"""One module per file format. Importing this package registers them all, so supporting a
new format takes one new file here."""
from importlib import import_module
from pkgutil import iter_modules

for module in iter_modules(__path__):
    import_module(f"{__name__}.{module.name}")
