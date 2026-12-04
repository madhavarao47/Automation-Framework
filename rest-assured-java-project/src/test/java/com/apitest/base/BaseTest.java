package com.apitest.base;

import io.restassured.RestAssured;
import org.testng.annotations.BeforeSuite;

public class BaseTest {
    @BeforeSuite
    public void globalSetup() {
        RestAssured.baseURI = System.getProperty("baseUrl", "https://jsonplaceholder.typicode.com/users/1");
    }
}
