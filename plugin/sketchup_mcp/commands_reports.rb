# commands_reports.rb — Comandos de informes de cantidades (v1.8.0).
#
# write_report_file: escribe un informe QTO (CSV/JSON/XLSX) generado por
# el servidor MCP dentro de las raíces de exportación. El contenido lo
# produce Python (motor declarativo ADR-006); Ruby solo valida la ruta y
# persiste con auditoría:
#
# - Security::FilePolicy.check_write!: raíces de exportación, anti
#   traversal/symlinks y política de sobrescritura EXPLÍCITA (permiso
#   files.overwrite del cliente + overwrite=true).
# - Extensiones permitidas: .csv, .json, .xlsx, .md, .ifc (nunca código
#   ejecutable; .md llegó en v1.10 para los informes de revisiones e
#   .ifc para el archivo de referencia de la validación IFC §5: es
#   texto STEP ISO-10303-21 inerte, escrito por
#   validate_ifc_mapping).
# - Límite de tamaño (10 MiB) y contenido en binario para XLSX (base64).
#
# This software is released under the MIT License.

module SketchupMCP
  module Commands
    REPORT_MAX_BYTES = 10 * 1024 * 1024
    REPORT_EXTENSIONS = %w[csv json xlsx md ifc].freeze

    register('write_report_file') do |args|
      require_args(args, 'path', 'format')
      fmt = args['format'].to_s.downcase
      unless REPORT_EXTENSIONS.include?(fmt)
        raise ArgumentError,
              "Formato '#{fmt}' no permitido. Usa: " \
              "#{REPORT_EXTENSIONS.join(', ')}"
      end
      content = nil
      if args.key?('content_base64')
        begin
          content = args['content_base64'].to_s.unpack1('m')
        rescue StandardError
          raise ArgumentError, 'content_base64 no es base64 válido'
        end
      elsif args.key?('content')
        content = args['content'].to_s.dup.force_encoding('UTF-8')
      else
        raise ArgumentError, "Falta el argumento 'content' o 'content_base64'"
      end
      raise ArgumentError, 'El informe está vacío' if content.nil? || content.empty?
      if content.bytesize > REPORT_MAX_BYTES
        raise ArgumentError,
              "El informe supera el límite de #{REPORT_MAX_BYTES / 1024 / 1024} MiB"
      end
      canonical = Security::FilePolicy.check_write!(
        args['path'], overwrite: args['overwrite'] == true,
        client: current_client
      )
      ext = File.extname(canonical).delete('.').downcase
      unless ext == fmt
        raise SecurityError,
              "La extensión '.#{ext}' no coincide con el formato '#{fmt}' " \
              'del informe; usa una extensión coherente con el formato'
      end
      # Directorio padre creado de forma segura: check_write! ya lo dejó
      # dentro de una raíz real (los archivos de informe no ejecutan
      # código, pero no se escriben más allá de lo pedido).
      dir = File.dirname(canonical)
      require 'fileutils'
      FileUtils.mkdir_p(dir) unless File.directory?(dir)
      File.binwrite(canonical, content)
      require 'digest'
      Security::Audit.record('report.write',
        client: current_client && current_client['id'],
        path: canonical, bytes: content.bytesize, format: fmt)
      {
        path: canonical,
        bytes: content.bytesize,
        format: fmt,
        sha256: Digest::SHA256.hexdigest(content)
      }
    end
  end
end
