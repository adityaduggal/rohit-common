# Website Settings Guide

**Website Settings** controls the public website and the login page. Only some of its fields change the desk (the screens after login). Click a section to open it.

Related guides:

- [Navbar Guide](navbar.md): the logo, menus and colors of the desk navbar.
- [Rohit Settings Guide](rohit-settings.md): company settings for files, GST, email and access.

When you save, the website cache clears. Reload the page to see a change.

## Which logo do I change

| Place of the logo | Where to set it |
|---|---|
| Top left of the desk | [Application Logo in Navbar Settings](navbar.md#application-logo) |
| Top left of the public website | **Brand Image** or **Brand HTML**, section [Brand](#brand) |
| Loading screen of the desk | **Splash Image**, section [Brand](#brand) |
| Login page | **App Logo**, section [Login Page](#login-page) |
| Browser tab | **FavIcon**, section [Brand](#brand) |
| Bottom of the website | **Footer Logo**, section [Footer](#footer) |

Upload each image as a public file. A visitor who is not logged in cannot see a private file.

## Landing Page

| Field | What it does |
|---|---|
| **Home Page** | The page that opens at the website address, for example `home`, `login`, `products`, `blog`, `about` or `contact`. The system clears a page that does not exist. |
| **Title Prefix** | Text before each page title in the browser tab: "Prefix - Title". |
| **Website Theme** | Colors and fonts of the public website. It does not change the desk. For the desk, see [Desk Navbar colors](navbar.md#desk-navbar-colors). |

**Home Page** is the last choice. A home page of the role of the user comes first. For a logged-in user, the home page in Portal Settings comes next. A home page that an app sets also wins over this field.

## Brand

| Field | What it does | If empty |
|---|---|---|
| **Brand Image** | Logo at the top left of the public website. It shows only when **Brand HTML** is empty. Use a width of about 150 px and a transparent background. The company data that search engines read also uses it as the logo. | The website shows **Brand HTML**, or the word "Home". |
| **Splash Image** | Image on the loading screen while the desk opens. | The ERPNext "E" logo. |
| **Brand HTML** | HTML at the top left of the public website, for example an `<img>` tag of 200 px by 30 px. It wins over **Brand Image**. | The website shows **Brand Image**. |
| **Set Banner from Image** | Button. It replaces **Brand HTML** with an `<img>` tag of the **Brand Image**. | |
| **FavIcon** | Small icon in the browser tab of the website. Use an `.ico` file of 16 by 16 px. | The ERPNext icon. |

## Navbar

This is the bar at the top of the public website. It is not the desk navbar.

| Field | What it does |
|---|---|
| **Top Bar Items** | The menu links. One row is one link. |
| **Hide Login** | Removes the **Login** link. |
| **Include Search in Top Bar** | Shows a search box. |
| **Show Language Picker** | Lets a visitor select a language. |

Columns of **Top Bar Items**:

| Column | What it does |
|---|---|
| **Label** | Text of the link. |
| **URL** | Page that opens. Keep it empty for a row that is the parent of a drop-down menu. |
| **Open URL in a New Tab** | Opens the page in a new browser tab. |
| **Align Right** | Puts the link on the right side. |
| **Parent Label** | Puts the row in the drop-down menu of that parent. The parent must have no **URL**. |
| **Icon** | Image that shows instead of the label. The footer links use it. The top menu shows the label. |

## Navbar Template

| Field | What it does |
|---|---|
| **Navbar Template** | Design of the website navbar. **Standard Navbar** uses the fields of the sections [Brand](#brand) and [Navbar](#navbar). A different template can ignore some of them. |
| **Edit Values** | Button for the content of a template that is not standard. |
| **Call To Action** | Text of a button in the website navbar, for example "Get a Quote". |
| **Call To Action URL** | Page that the button opens. |

## Banner

| Field | What it does |
|---|---|
| **Banner HTML** | HTML that shows above the website navbar, for example a notice. |

## Footer

| Field | What it does |
|---|---|
| **Footer Logo** | Logo in the footer. |
| **Copyright** | Text after the © sign. |
| **Address** | Address and legal information in the footer. |
| **Footer Items** | Links in the footer. The columns are the same as in [Top Bar Items](#navbar). |
| **Footer Template** | Design of the footer. **Standard Footer** uses the fields of this section. |
| **Edit Values** | Button for the content of a template that is not standard. |
| **Hide Footer Signup** | Removes the email signup box from the footer. |

## Integrations

| Field | What it does |
|---|---|
| **Enable In App Website Tracking** | Records the page views of the website in this system. |
| **Enable Google Indexing** | Tells Google about changed pages. First enable the Google API in **Google Settings**. |
| **Authorize API Indexing Access** | Button that gives this system access to the Google Indexing API. It shows after you enable Google Indexing. |
| **Google Analytics ID** | ID of your Google Analytics account. Empty means no Google Analytics. |
| **Google Analytics Anonymize IP** | Hides part of the visitor IP address from Google Analytics. |

## Login Page

| Field | What it does | If empty |
|---|---|---|
| **App Name** | Name in the title "Login to ..." of the login page. | The app name of **System Settings**. |
| **App Logo** | Logo on the login page. It does not change the desk logo. | The ERPNext logo. |
| **Disable Signup** | Removes the signup link from the login page. | |

## HTML Header Robots and Redirects

Ask your website developer before you change these fields. A wrong value can break the website or hide it from search engines.

| Field | What it does |
|---|---|
| **Subdomain** | Read only. The hosting provider sets it. |
| **&lt;head&gt; HTML** | Extra HTML in the head of each website page, for example to verify the website for a search engine. |
| **Robots.txt** | Rules for search engine robots. The website shows them at `/robots.txt`. |
| **Route Redirects** | Sends a visitor from an old page address (**Source**) to a new one (**Target**). |
