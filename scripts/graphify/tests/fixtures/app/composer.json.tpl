{
    "type": "project",
    "license": "MIT",
    "require": {
        "php": ">=8.2",
        "symfony/config": "__SYMFONY__.*",
        "symfony/console": "__SYMFONY__.*",
        "symfony/dependency-injection": "__SYMFONY__.*",
        "symfony/dotenv": "__SYMFONY__.*",
        "symfony/framework-bundle": "__SYMFONY__.*",
        "symfony/http-kernel": "__SYMFONY__.*",
        "symfony/messenger": "__SYMFONY__.*",
        "symfony/runtime": "__SYMFONY__.*",
        "symfony/stopwatch": "__SYMFONY__.*",
        "symfony/workflow": "__SYMFONY__.*",
        "symfony/yaml": "__SYMFONY__.*"
    },
    "config": {
        "allow-plugins": {"symfony/runtime": true},
        "sort-packages": true
    },
    "autoload": {
        "psr-4": {"App\\": "src/"}
    }
}
