import QtQuick
import qs.Common
import qs.Widgets
import qs.Modules.Plugins

PluginSettings {
    id: root
    pluginId: "qweather"

    StyledText {
        width: parent.width
        text: I18n.trFor("qweather", "QWeather")
        font.pixelSize: Theme.fontSizeLarge
        font.weight: Font.Medium
        color: Theme.surfaceText
    }

    StyledText {
        width: parent.width
        text: I18n.trFor("qweather", "Create a project and credentials at dev.qweather.com. The API Host is account-specific and shown in the console under Settings. For JWT, upload the Ed25519 public key to the project credentials.")
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }

    SelectionSetting {
        id: authMethod
        settingKey: "authMethod"
        label: I18n.trFor("qweather", "Authentication")
        description: I18n.trFor("qweather", "API Key is simple; JWT is more secure and recommended by QWeather")
        options: [
            {
                label: I18n.trFor("qweather", "API Key"),
                value: "apikey"
            },
            {
                label: I18n.trFor("qweather", "JWT"),
                value: "jwt"
            }
        ]
        defaultValue: "apikey"
    }

    StringSetting {
        settingKey: "apiHost"
        label: I18n.trFor("qweather", "API Host")
        description: I18n.trFor("qweather", "Account-specific API Host, for example abcd1234.qweatherapi.com (required)")
        placeholder: "abcd1234.qweatherapi.com"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "apikey"
        settingKey: "apiKey"
        label: I18n.trFor("qweather", "API Key")
        description: I18n.trFor("qweather", "The API KEY from the project credentials")
        placeholder: I18n.trFor("qweather", "Enter API Key")
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtDeveloperId"
        label: I18n.trFor("qweather", "Developer ID (iss)")
        description: I18n.trFor("qweather", "Developer ID from Settings in the console, starting with Q")
        placeholder: "Q12345ABCD"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtProjectId"
        label: I18n.trFor("qweather", "Project ID (sub)")
        description: I18n.trFor("qweather", "Project ID from Project Management in the console")
        placeholder: "ABCDE23456"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtKeyId"
        label: I18n.trFor("qweather", "Key ID (kid)")
        description: I18n.trFor("qweather", "ID of the JWT credential")
        placeholder: "ABCDE12345"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtPrivateKey"
        label: I18n.trFor("qweather", "Private Key Path")
        description: I18n.trFor("qweather", "Ed25519 PKCS8 PEM private key file; JWT requires python-cryptography")
        placeholder: "~/.config/dms/qweather-private.pem"
        defaultValue: ""
    }

    SliderSetting {
        settingKey: "forecastDays"
        label: I18n.trFor("qweather", "Forecast Days")
        description: I18n.trFor("qweather", "QWeather free subscriptions support 3–7 days; paid plans up to 10 days")
        defaultValue: 7
        minimum: 3
        maximum: 10
        unit: I18n.trFor("qweather", "days")
    }

    StyledText {
        width: parent.width
        text: I18n.trFor("qweather", "Changes save when you leave a field. Weather uses the new credentials on the next refresh (every 15 minutes by default).")
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }
}
