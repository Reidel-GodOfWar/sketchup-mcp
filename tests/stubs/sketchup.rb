# sketchup.rb (stub de tests) — En SketchUp real este archivo (en Tools/)
# define el módulo Sketchup y la API global de Ruby.
#
# Aquí es un no-op intencional: los harness de test (sketchup_mock.rb y
# test_plugin_load.py) pre-definen los stubs de la API ANTES de cargar el
# plugin. Este archivo solo debe existir para que el
# `require 'sketchup.rb'` del punto de entrada funcione fuera de SketchUp.
