package com.example.qa.pages;

import com.example.qa.base.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

public class LoginPage extends BasePage {
    private final By usernameInput = By.id("username");
    private final By signInButton = By.id("sign-in");

    public LoginPage(WebDriver driver) {
        super(driver);
    }

    public void signIn(String user) {
        type(usernameInput, user);
        click(signInButton);
    }
}
