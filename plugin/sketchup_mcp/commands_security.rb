# commands_security.rb — Comandos de auditoría de v1.6 (Security Foundation).
#
# Solo para clientes con el permiso security.manage (perfil admin):
# la auditoría es la evidencia de quién hizo qué; los observadores y
# modeladores no la necesitan. Ningún secreto aparece en las respuestas
# (Audit#scrub ya filtra token/secret/mac/key/password/code).
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    # Devuelve eventos del registro de auditoría (verificados: se valida
    # la cadena de hashes completa en cada lectura) con filtros.
    register('get_audit_log') do |args|
      limit = args['limit'] ? args['limit'].to_i : 500
      limit = 5000 if limit > 5000
      limit = 1 if limit < 1
      entries, chain_valid, first_bad = Security::Audit.read_verified(
        limit: limit, event: args['event'], since: args['since']
      )
      {
        chain_valid: chain_valid,
        first_bad_index: first_bad,
        total_returned: entries.length,
        events: entries
      }
    end

    # Exporta el registro completo (cronológico) a un archivo dentro de
    # las raíces de exportación; respeta además la política de
    # sobrescritura explícita.
    register('export_audit_log') do |args|
      require_args(args, 'path')
      canonical = Security::FilePolicy.check_write!(
        args['path'], overwrite: args['overwrite'] == true,
        client: current_client
      )
      Security::Audit.export!(canonical)
    end
  end
end
