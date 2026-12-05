import QtQuick
import qs.Common
import qs.Widgets
import qs.Modules.Plugins

PluginSettings {
    id: root
    pluginId: "qweather"

    StyledText {
        width: parent.width
        text: "和风天气"
        font.pixelSize: Theme.fontSizeLarge
        font.weight: Font.Medium
        color: Theme.surfaceText
    }

    StyledText {
        width: parent.width
        text: "在 dev.qweather.com 创建项目和凭据。API Host 是账号专属地址，在控制台“设置”里查看。JWT 方式还需要把 Ed25519 公钥上传到项目凭据。"
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }

    SelectionSetting {
        id: authMethod
        settingKey: "authMethod"
        label: "认证方式"
        description: "API Key 简单；JWT 更安全，也是和风推荐的方式"
        options: [
            {
                label: "API Key",
                value: "apikey"
            },
            {
                label: "JWT",
                value: "jwt"
            }
        ]
        defaultValue: "apikey"
    }

    StringSetting {
        settingKey: "apiHost"
        label: "API Host"
        description: "账号专属 API Host，例如 abcd1234.qweatherapi.com，必填"
        placeholder: "abcd1234.qweatherapi.com"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "apikey"
        settingKey: "apiKey"
        label: "API Key"
        description: "项目凭据中的 API KEY"
        placeholder: "请输入 API Key"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtDeveloperId"
        label: "Developer ID (iss)"
        description: "控制台“设置”里的开发者 ID，Q 开头"
        placeholder: "Q12345ABCD"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtProjectId"
        label: "Project ID (sub)"
        description: "控制台“项目管理”里的项目 ID"
        placeholder: "ABCDE23456"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtKeyId"
        label: "Key ID (kid)"
        description: "JWT 凭据的 ID"
        placeholder: "ABCDE12345"
        defaultValue: ""
    }

    StringSetting {
        visible: authMethod.value === "jwt"
        settingKey: "jwtPrivateKey"
        label: "私钥路径"
        description: "Ed25519 PKCS8 PEM 私钥文件；JWT 方式需要 python-cryptography"
        placeholder: "~/.config/dms/qweather-private.pem"
        defaultValue: ""
    }

    SliderSetting {
        settingKey: "forecastDays"
        label: "逐日预报天数"
        description: "和风免费订阅支持 3–7 天；付费可到 10 天"
        defaultValue: 7
        minimum: 1
        maximum: 10
        unit: "天"
    }

    StyledText {
        width: parent.width
        text: "填写后离开输入框即保存。天气会在下一次刷新时使用新凭据（默认 15 分钟一次）。"
        font.pixelSize: Theme.fontSizeSmall
        color: Theme.surfaceVariantText
        wrapMode: Text.WordWrap
    }
}
