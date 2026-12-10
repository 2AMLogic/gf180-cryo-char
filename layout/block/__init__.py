"""The device characterization block the shared Run 3 die places (issue #405).

One pad-free hard macro, ``cryo_char_block``, holding the readout controller,
the 29 analog selection banks, the MIM specimens and the specimen banks that
fit the shared die's ``cryo-char`` region. ``contract.json`` is the interface;
``macros.py`` the catalogue of the masters; ``floorplan.py`` the placement;
``fit.py`` the fit study; ``build.py`` the GDS, DEF, LEF and manifest.
"""
