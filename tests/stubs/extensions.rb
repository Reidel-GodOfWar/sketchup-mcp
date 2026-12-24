# extensions.rb (stub de tests) — En SketchUp real este archivo (en Tools/)
# define la clase SketchupExtension y Sketchup.register_extension, que
# carga la extensión de forma SÍNCRONA cuando está habilitada.
#
# Aquí es un no-op intencional: cada harness define su propia versión de
# register_extension (con la carga síncrona real, extensions.rb:197) para
# poder detectar regresiones en el orden de definición del módulo
# (issue #1: NoMethodError `loaded?' en SketchUp Pro 2024).
