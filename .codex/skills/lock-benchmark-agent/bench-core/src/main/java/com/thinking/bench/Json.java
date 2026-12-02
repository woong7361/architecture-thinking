package com.thinking.bench;

import java.util.List;
import java.util.Map;

/** 의존성 없는 최소 JSON 출력. Map, List, 문자열, 숫자, 불리언, null, 숫자 배열만 다룬다. NaN은 null로 적는다. */
public final class Json {
    private Json() {
    }

    public static String write(Object value) {
        StringBuilder sb = new StringBuilder();
        write(sb, value, 0);
        sb.append('\n');
        return sb.toString();
    }

    private static void write(StringBuilder sb, Object value, int depth) {
        switch (value) {
            case null -> sb.append("null");
            case String s -> string(sb, s);
            case Boolean b -> sb.append(b);
            case Double d -> sb.append(d.isNaN() || d.isInfinite() ? "null" : trim(d));
            case Float f -> sb.append(f.isNaN() || f.isInfinite() ? "null" : trim(f));
            case Number n -> sb.append(n);
            case Enum<?> e -> string(sb, e.name());
            case long[] array -> {
                sb.append('[');
                for (int i = 0; i < array.length; i++) {
                    if (i > 0) sb.append(", ");
                    sb.append(array[i]);
                }
                sb.append(']');
            }
            case double[] array -> {
                sb.append('[');
                for (int i = 0; i < array.length; i++) {
                    if (i > 0) sb.append(", ");
                    sb.append(Double.isNaN(array[i]) ? "null" : trim(array[i]));
                }
                sb.append(']');
            }
            case int[] array -> {
                sb.append('[');
                for (int i = 0; i < array.length; i++) {
                    if (i > 0) sb.append(", ");
                    sb.append(array[i]);
                }
                sb.append(']');
            }
            case Map<?, ?> map -> {
                if (map.isEmpty()) {
                    sb.append("{}");
                    return;
                }
                sb.append("{\n");
                int i = 0;
                for (Map.Entry<?, ?> entry : map.entrySet()) {
                    if (i++ > 0) sb.append(",\n");
                    indent(sb, depth + 1);
                    string(sb, String.valueOf(entry.getKey()));
                    sb.append(": ");
                    write(sb, entry.getValue(), depth + 1);
                }
                sb.append('\n');
                indent(sb, depth);
                sb.append('}');
            }
            case List<?> list -> {
                if (list.isEmpty()) {
                    sb.append("[]");
                    return;
                }
                sb.append("[\n");
                for (int i = 0; i < list.size(); i++) {
                    if (i > 0) sb.append(",\n");
                    indent(sb, depth + 1);
                    write(sb, list.get(i), depth + 1);
                }
                sb.append('\n');
                indent(sb, depth);
                sb.append(']');
            }
            default -> string(sb, String.valueOf(value));
        }
    }

    private static String trim(double d) {
        if (d == Math.rint(d) && Math.abs(d) < 1e15) {
            return Long.toString((long) d) + ".0";
        }
        return String.format(java.util.Locale.ROOT, "%.4f", d).replaceAll("0+$", "").replaceAll("\\.$", ".0");
    }

    private static void indent(StringBuilder sb, int depth) {
        sb.append("  ".repeat(depth));
    }

    private static void string(StringBuilder sb, String s) {
        sb.append('"');
        for (char c : s.toCharArray()) {
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> {
                    if (c < 0x20) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
                }
            }
        }
        sb.append('"');
    }
}
