# json_min.rb — Serialización JSON mínima para SketchUp MCP.
#
# SketchUp en Windows distribuye un Ruby recortado sin la librería estándar
# `json`, por lo que este módulo implementa lo estrictamente necesario:
# parsear peticiones entrantes y serializar respuestas.
#
# This software is released under the MIT License.

module SketchupMCP
  # Parser/serializador JSON minimalista (sin dependencias externas).
  module JsonMin
    module_function

    WHITESPACE = /[ \t\r\n]/

    class ParseError < StandardError; end

    # ------------------------------------------------------------------
    # Parse
    # ------------------------------------------------------------------

    def parse(text)
      # JSON es UTF-8 por especificación. Las líneas llegan de un socket TCP
      # con codificación BINARY (ASCII-8BIT): si no se fuerza UTF-8, los
      # caracteres no-ASCII producen strings BINARY que nunca comparan
      # iguales (String#== exige la misma codificación con bytes altos) y
      # rompen la interpolación con literales UTF-8 (CompatibilityError).
      text = text.to_s.dup
      text.force_encoding(Encoding::UTF_8) unless text.encoding == Encoding::UTF_8
      @scanner = text
      @pos = 0
      value = parse_value
      skip_ws
      if @pos != text.length
        raise ParseError, "Carácter inesperado en la posición #{@pos}"
      end
      value
    end

    def skip_ws
      @pos += 1 while @pos < @scanner.length && @scanner[@pos] =~ WHITESPACE
    end

    def parse_value
      skip_ws
      ch = peek
      case ch
      when '{' then parse_object
      when '[' then parse_array
      when '"' then parse_string
      when 't' then parse_literal('true', true)
      when 'f' then parse_literal('false', false)
      when 'n' then parse_literal('null', nil)
      when nil then raise ParseError, 'JSON truncado'
      else parse_number
      end
    end

    def peek
      @scanner[@pos]
    end

    def parse_literal(word, value)
      if @scanner[@pos, word.length] == word
        @pos += word.length
        value
      else
        raise ParseError, "Literal inválido en la posición #{@pos}"
      end
    end

    def parse_object
      @pos += 1 # {
      obj = {}
      skip_ws
      if peek == '}'
        @pos += 1
        return obj
      end
      loop do
        skip_ws
        raise ParseError, 'Se esperaba una clave de tipo string' unless peek == '"'
        key = parse_string
        skip_ws
        raise ParseError, "Se esperaba ':' en la posición #{@pos}" unless peek == ':'
        @pos += 1
        obj[key] = parse_value
        skip_ws
        case peek
        when ','
          @pos += 1
        when '}'
          @pos += 1
          return obj
        else
          raise ParseError, "Se esperaba ',' o '}' en la posición #{@pos}"
        end
      end
    end

    def parse_array
      @pos += 1 # [
      arr = []
      skip_ws
      if peek == ']'
        @pos += 1
        return arr
      end
      loop do
        arr << parse_value
        skip_ws
        case peek
        when ','
          @pos += 1
        when ']'
          @pos += 1
          return arr
        else
          raise ParseError, "Se esperaba ',' o ']' en la posición #{@pos}"
        end
      end
    end

    ESCAPES = {
      '"' => '"', '\\' => '\\', '/' => '/',
      'b' => "\b", 'f' => "\f", 'n' => "\n", 'r' => "\r", 't' => "\t"
    }.freeze

    def parse_string
      @pos += 1 # "
      out = +''
      loop do
        ch = @scanner[@pos]
        raise ParseError, 'String sin terminar' if ch.nil?
        if ch == '"'
          @pos += 1
          return out
        elsif ch == '\\'
          esc = @scanner[@pos + 1]
          raise ParseError, 'Escape sin terminar' if esc.nil?
          if ESCAPES.key?(esc)
            out << ESCAPES[esc]
            @pos += 2
          elsif esc == 'u'
            hex = @scanner[@pos + 2, 4]
            raise ParseError, 'Escape \\u inválido' unless hex =~ /\A[0-9a-fA-F]{4}\z/
            code = hex.to_i(16)
            # Pares sustitutos UTF-16
            if code >= 0xD800 && code <= 0xDBFF && @scanner[@pos + 6, 2] == '\\u'
              low_hex = @scanner[@pos + 8, 4]
              if low_hex =~ /\A[0-9a-fA-F]{4}\z/
                low = low_hex.to_i(16)
                if low >= 0xDC00 && low <= 0xDFFF
                  code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                  @pos += 6
                end
              end
            end
            out << [code].pack('U')
            @pos += 6
          else
            raise ParseError, "Escape inválido: \\#{esc}"
          end
        else
          out << ch
          @pos += 1
        end
      end
    end

    NUMBER_RE = /\A-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/

    def parse_number
      rest = @scanner[@pos..-1]
      m = NUMBER_RE.match(rest)
      raise ParseError, "Número inválido en la posición #{@pos}" if m.nil?
      @pos += m[0].length
      str = m[0]
      if str =~ /[.eE]/
        str.to_f
      else
        str.to_i
      end
    end

    # ------------------------------------------------------------------
    # Generate
    # ------------------------------------------------------------------

    def generate(obj)
      case obj
      when nil then 'null'
      when true then 'true'
      when false then 'false'
      when Integer, Float then number_to_s(obj)
      when String then quote(obj)
      when Array then '[' + obj.map { |e| generate(e) }.join(',') + ']'
      when Hash then '{' + obj.map { |k, v| quote(k.to_s) + ':' + generate(v) }.join(',') + '}'
      else quote(obj.to_s)
      end
    end

    def number_to_s(num)
      return num.to_s unless num.is_a?(Float)
      if num.nan? || num.infinite?
        'null'
      elsif num == num.to_i && num.abs < 1e15
        num.to_i.to_s
      else
        num.to_s
      end
    end

    REVERSE_ESCAPES = {
      "\b" => '\\b', "\f" => '\\f', "\n" => '\\n',
      "\r" => '\\r', "\t" => '\\t', '"' => '\\"', '\\' => '\\\\'
    }.freeze

    def quote(str)
      out = +'"'
      str.each_char do |ch|
        esc = REVERSE_ESCAPES[ch]
        if esc
          out << esc
        elsif ch.ord < 0x20
          out << format('\\u%04x', ch.ord)
        else
          out << ch
        end
      end
      out << '"'
      out
    end
  end
end
