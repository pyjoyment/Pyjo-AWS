# /// script
# requires-python = ">=3.12"
# dependencies = ["Pyjo-AWS"]
#
# [tool.uv.sources]
# Pyjo-AWS = { path = "../../.." }
# ///
import Pyjo.Promise

from Pyjoyment.Lite import *


# The metrics of the application and of Pyjoyment, in the log of the function, of which CloudWatch makes metrics. The
# status of an order is a dimension of its metric too
plugin('CloudWatch', namespace='Shop', dimensions=['http.route', 'http.response.status_code', 'status'])

# The metric of the application, which Lambda cannot know
orders = app.metrics.meter('shop').create_counter('shop.orders', unit='{order}', description='Orders.')


@get('/')
def index(c):
    c.render(text='Hello Pyjoyment on AWS Lambda, with metrics!')


@post('/orders')
def order(c):
    paid = (c.req.json('/amount') or 0) > 0
    orders.add(1, {'status': 'paid' if paid else 'declined'})
    c.render(json={'paid': paid}, status=201)


# A route of a known duration, whose body comes in two chunks
@get('/slow')
async def slow(c):
    c.res.headers.content_type = 'text/plain'
    c.write_chunk(b'slow')
    await Pyjo.Promise.timer(0.3)
    c.write_chunk(b' body\n')
    c.finish()


# The handler "app.handler" of the event function, and the command of the arguments otherwise
handler = app.start()
