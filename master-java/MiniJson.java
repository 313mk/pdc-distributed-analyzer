import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

final class MiniJson {
    private MiniJson() {}

    static Object parse(String text) {
        Parser parser = new Parser(text);
        parser.skipWhitespace();
        Object value = parser.readValue();
        parser.skipWhitespace();
        if (parser.position < parser.length) {
            throw new IllegalArgumentException("trailing characters in JSON");
        }
        return value;
    }

    static String escape(String text) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if (c < 0x20) out.append(String.format("\\u%04x", (int) c));
                    else out.append(c);
                }
            }
        }
        return out.toString();
    }

    private static final class Parser {
        final String text;
        final int length;
        int position;

        Parser(String text) {
            this.text = text;
            this.length = text.length();
        }

        void skipWhitespace() {
            while (position < length && Character.isWhitespace(text.charAt(position))) position++;
        }

        Object readValue() {
            if (position >= length) throw new IllegalArgumentException("unexpected end of JSON");
            char c = text.charAt(position);
            switch (c) {
                case '{' -> { return readObject(); }
                case '[' -> { return readArray(); }
                case '"' -> { return readString(); }
                case 't' -> { expect("true"); return Boolean.TRUE; }
                case 'f' -> { expect("false"); return Boolean.FALSE; }
                case 'n' -> { expect("null"); return null; }
                default -> { return readNumber(); }
            }
        }

        Map<String, Object> readObject() {
            Map<String, Object> map = new LinkedHashMap<>();
            position++;
            skipWhitespace();
            if (peek() == '}') {
                position++;
                return map;
            }
            while (true) {
                skipWhitespace();
                if (peek() != '"') throw new IllegalArgumentException("expected string key");
                String key = readString();
                skipWhitespace();
                if (peek() != ':') throw new IllegalArgumentException("expected ':'");
                position++;
                skipWhitespace();
                map.put(key, readValue());
                skipWhitespace();
                char c = peek();
                if (c == ',') {
                    position++;
                    continue;
                }
                if (c == '}') {
                    position++;
                    return map;
                }
                throw new IllegalArgumentException("expected ',' or '}'");
            }
        }

        List<Object> readArray() {
            List<Object> list = new ArrayList<>();
            position++;
            skipWhitespace();
            if (peek() == ']') {
                position++;
                return list;
            }
            while (true) {
                skipWhitespace();
                list.add(readValue());
                skipWhitespace();
                char c = peek();
                if (c == ',') {
                    position++;
                    continue;
                }
                if (c == ']') {
                    position++;
                    return list;
                }
                throw new IllegalArgumentException("expected ',' or ']'");
            }
        }

        String readString() {
            position++;
            StringBuilder out = new StringBuilder();
            while (true) {
                if (position >= length) throw new IllegalArgumentException("unterminated string");
                char c = text.charAt(position++);
                if (c == '"') return out.toString();
                if (c == '\\') {
                    if (position >= length) throw new IllegalArgumentException("bad escape");
                    char e = text.charAt(position++);
                    switch (e) {
                        case '"' -> out.append('"');
                        case '\\' -> out.append('\\');
                        case '/' -> out.append('/');
                        case 'n' -> out.append('\n');
                        case 'r' -> out.append('\r');
                        case 't' -> out.append('\t');
                        case 'b' -> out.append('\b');
                        case 'f' -> out.append('\f');
                        case 'u' -> {
                            if (position + 4 > length) {
                                throw new IllegalArgumentException("bad unicode escape");
                            }
                            out.append((char) Integer.parseInt(text.substring(position, position + 4), 16));
                            position += 4;
                        }
                        default -> throw new IllegalArgumentException("bad escape: \\" + e);
                    }
                } else {
                    out.append(c);
                }
            }
        }

        Object readNumber() {
            int start = position;
            while (position < length && "-+.eE0123456789".indexOf(text.charAt(position)) >= 0) position++;
            String token = text.substring(start, position);
            if (token.isEmpty()) throw new IllegalArgumentException("invalid JSON value");
            try {
                return Long.parseLong(token);
            } catch (NumberFormatException first) {
                try {
                    return Double.parseDouble(token);
                } catch (NumberFormatException second) {
                    throw new IllegalArgumentException("invalid number: " + token);
                }
            }
        }

        char peek() {
            if (position >= length) throw new IllegalArgumentException("unexpected end of JSON");
            return text.charAt(position);
        }

        void expect(String word) {
            if (!text.startsWith(word, position)) throw new IllegalArgumentException("expected " + word);
            position += word.length();
        }
    }
}
