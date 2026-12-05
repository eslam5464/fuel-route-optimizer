# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/eslam5464/fuel-route-optimizer/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                          |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|---------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| config/\_\_init\_\_.py                        |        0 |        0 |        0 |        0 |    100% |           |
| config/settings.py                            |       38 |        0 |        0 |        0 |    100% |           |
| config/urls.py                                |        2 |        0 |        0 |        0 |    100% |           |
| config/wsgi.py                                |       16 |        0 |        0 |        0 |    100% |           |
| routing/\_\_init\_\_.py                       |        0 |        0 |        0 |        0 |    100% |           |
| routing/apps.py                               |        3 |        0 |        0 |        0 |    100% |           |
| routing/management/\_\_init\_\_.py            |        0 |        0 |        0 |        0 |    100% |           |
| routing/management/commands/\_\_init\_\_.py   |        0 |        0 |        0 |        0 |    100% |           |
| routing/management/commands/load\_places.py   |       40 |        0 |        6 |        0 |    100% |           |
| routing/management/commands/load\_stations.py |      123 |        2 |       28 |        2 |     97% |314-315, 332-\>exit |
| routing/models.py                             |       34 |        0 |        0 |        0 |    100% |           |
| routing/serializers.py                        |       95 |        0 |        2 |        0 |    100% |           |
| routing/services/\_\_init\_\_.py              |        0 |        0 |        0 |        0 |    100% |           |
| routing/services/geo.py                       |       54 |        0 |       10 |        0 |    100% |           |
| routing/services/geocoding.py                 |       52 |        0 |       14 |        0 |    100% |           |
| routing/services/optimizer.py                 |       54 |        0 |       12 |        0 |    100% |           |
| routing/services/place\_names.py              |       29 |        0 |        6 |        0 |    100% |           |
| routing/services/place\_search.py             |       36 |        0 |       12 |        0 |    100% |           |
| routing/services/planner.py                   |       58 |        0 |        2 |        0 |    100% |           |
| routing/services/providers.py                 |      111 |        0 |       16 |        0 |    100% |           |
| routing/services/station\_index.py            |       38 |        0 |        4 |        0 |    100% |           |
| routing/urls.py                               |        4 |        0 |        0 |        0 |    100% |           |
| routing/views.py                              |       44 |        0 |        0 |        0 |    100% |           |
| **TOTAL**                                     |  **831** |    **2** |  **112** |    **2** | **99%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/eslam5464/fuel-route-optimizer/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/eslam5464/fuel-route-optimizer/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/eslam5464/fuel-route-optimizer/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/eslam5464/fuel-route-optimizer/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Feslam5464%2Ffuel-route-optimizer%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/eslam5464/fuel-route-optimizer/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.