package com.apitest.config;

import java.io.FileInputStream;
import java.util.Properties;

public class ConfigReader {
    private static final Properties props = new Properties();
    static {
        try (FileInputStream fis = new FileInputStream("src/test/resources/config.properties")) {
            props.load(fis);
        } catch (Exception ignored) { }
    }
    public static String get(String key) { return props.getProperty(key); }
}
