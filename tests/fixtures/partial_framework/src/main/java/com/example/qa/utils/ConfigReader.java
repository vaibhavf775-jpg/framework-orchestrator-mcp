package com.example.qa.utils;

public final class ConfigReader {
    private ConfigReader() {
    }

    public static String get(String key) {
        return System.getProperty(key);
    }
}
