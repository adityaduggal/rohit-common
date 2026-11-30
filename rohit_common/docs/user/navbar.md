# Navbar Guide

The desk navbar is the bar at the top of each screen after login. Two settings control it:

| What you change | Where |
|---|---|
| Logo and menus | **Navbar Settings** |
| Background color and text color | **Rohit Settings**, section **Desk Navbar** |

The navbar of the public website is different. See [Navbar in the Website Settings Guide](website-settings.md#navbar).

Related guides:

- [Website Settings Guide](website-settings.md): website and login page.
- [Rohit Settings Guide](rohit-settings.md): all other company settings.

## Application Logo

Open **Navbar Settings**.

| Field | What it does | If empty |
|---|---|---|
| **Application Logo** | Logo at the top left of the desk. | The ERPNext "E" logo. |
| **Logo Width** | Width of the logo in pixels. | 24 pixels. |

1. Attach the image in **Application Logo**.
2. Click **Save**.
3. Reload the page with Ctrl+Shift+R.

This logo does not change the login page or the loading screen. See [Which logo do I change](website-settings.md#which-logo-do-i-change).

## Dropdown menus

**Navbar Settings** has two menus:

- **Settings Dropdown**: the menu under your picture.
- **Help Dropdown**: the menu under **Help**.

| Column | What it does |
|---|---|
| **Item Label** | Text of the menu entry. |
| **Item Type** | **Route** opens a page. **Action** runs a command. **Separator** draws a line. |
| **Route** | Page that opens, for the type **Route**. |
| **Action** | Command that runs, for the type **Action**. Ask a developer for the value. |
| **Hidden** | Removes the entry from the menu. |
| **Is Standard** | Read only. The entry came with the system. |

You cannot delete a standard entry. Tick **Hidden** instead.

Reload the page to see a change.

## Desk Navbar colors

The colors apply to the light theme and the dark theme. All users of this site see them.

| Field in Rohit Settings | What it does | If empty |
|---|---|---|
| **Navbar Color** | Background of the desk navbar. | The standard color. |
| **Navbar Text Color** | Text and icons of the desk navbar. The drop-down menus keep their colors. | The standard color. |

Each field links to a **Color** record.

1. Make sure that you have the roles **System Manager** and **Website Manager**.
2. Open the **Color** list and click **New**.
3. Give the color a name, for example "Company Blue".
4. Select the color, and save.
5. Open **Rohit Settings**, section **Desk Navbar**.
6. Select the record in **Navbar Color** or **Navbar Text Color**.
7. Click **Save**, and reload the page.

Use a text color that you can read on the background color. Check the light theme and the dark theme.

If you change a **Color** record, the navbar changes after the next reload. To get the standard colors again, clear the two fields.
